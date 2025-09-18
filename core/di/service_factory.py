"""服务工厂

提供便捷的服务创建和依赖注入方法。
"""

import logging
from typing import TypeVar

from core.di.service_container import get_container
from core.interfaces.data_catalog_service import IDataCatalogService
from services.gap_analysis_service import GapAnalysisService

# 导入类以便测试可以访问模块属性
from services.unified_data_downloader import UnifiedDataDownloader

T = TypeVar("T")


class ServiceFactory:
    """服务工厂类

    提供统一的服务创建接口，支持依赖注入和向后兼容。
    """

    def __init__(self):
        self.container = get_container()
        self.logger = logging.getLogger(__name__)

    def create_unified_data_downloader(self, catalog_service: IDataCatalogService = None):
        """创建UnifiedDataDownloader实例

        Args:
            catalog_service: 可选的数据目录服务实例

        Returns:
            UnifiedDataDownloader实例
        """
        # 如果没有提供catalog_service，尝试从容器获取
        if catalog_service is None:
            catalog_service = self.container.get(IDataCatalogService)

        # 创建实例并注入依赖
        downloader = UnifiedDataDownloader()
        downloader._initialize(catalog_service=catalog_service)

        self.logger.info("创建UnifiedDataDownloader实例")
        return downloader

    def create_gap_analysis_service(self, catalog_service: IDataCatalogService = None):
        """创建GapAnalysisService实例

        Args:
            catalog_service: 可选的数据目录服务实例

        Returns:
            GapAnalysisService实例
        """
        # 如果没有提供catalog_service，尝试从容器获取
        if catalog_service is None:
            catalog_service = self.container.get(IDataCatalogService)

        # 创建实例并注入依赖
        service = GapAnalysisService()
        service._initialize(catalog_service=catalog_service)

        self.logger.info("创建GapAnalysisService实例")
        return service

    def get_data_catalog_service(self) -> IDataCatalogService | None:
        """获取数据目录服务实例

        Returns:
            数据目录服务实例或None
        """
        return self.container.get(IDataCatalogService)


# 全局服务工厂实例
_factory = ServiceFactory()


def get_service_factory() -> ServiceFactory:
    """获取全局服务工厂"""
    return _factory


def get_factory() -> ServiceFactory:
    """获取全局服务工厂（向后兼容别名）"""
    return get_service_factory()


def create_unified_data_downloader(catalog_service: IDataCatalogService = None):
    """便捷方法：创建UnifiedDataDownloader实例"""
    return get_service_factory().create_unified_data_downloader(catalog_service)


def create_gap_analysis_service(catalog_service: IDataCatalogService = None):
    """便捷方法：创建GapAnalysisService实例"""
    return get_service_factory().create_gap_analysis_service(catalog_service)


def get_data_catalog_service() -> IDataCatalogService | None:
    """便捷方法：获取数据目录服务实例"""
    return get_service_factory().get_data_catalog_service()
