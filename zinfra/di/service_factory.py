"""服务工厂
负责创建和配置各种服务实例。

⚠️ 废弃警告：
此模块已废弃，请使用 zservices.governance.service_factory.ServiceGovernanceFactory
该模块仅保留向后兼容性，将在未来版本中移除。

重构说明：
- 移除对zservices的直接依赖，使用适配器模式
- 通过share层抽象接口解耦
- 保持向后兼容的API
"""

import logging
import warnings
from typing import TypeVar

from share.interfaces import IServiceFactoryAdapter

logger = logging.getLogger(__name__)

T = TypeVar("T")

# 发出废弃警告
warnings.warn(
    "zinfra.di.service_factory 已废弃，"
    "请使用 zservices.governance.service_factory.ServiceGovernanceFactory",
    DeprecationWarning,
    stacklevel=2
)


class ServiceFactory:
    """服务工厂
    提供统一的服务构建和注册容器。

    重构后通过适配器模式委托给具体实现。
    """

    def __init__(self):
        self.logger = logging.getLogger(__name__)
        self._adapter: IServiceFactoryAdapter | None = None

    @property
    def adapter(self) -> IServiceFactoryAdapter:
        """获取服务工厂适配器"""
        if self._adapter is None:
            # 尝试获取适配器，如果不存在则抛出运行时错误
            try:
                # 动态导入适配器模块
                import importlib
                adapter_module = importlib.import_module("zinfra.adapters")
                get_service_factory_adapter = adapter_module.get_service_factory_adapter
                self._adapter = get_service_factory_adapter()
            except (ImportError, ModuleNotFoundError, AttributeError) as e:
                raise RuntimeError("服务工厂适配器不可用") from e
        
        # 确保返回类型正确
        if self._adapter is not None:
            return self._adapter
        else:
            raise RuntimeError("服务工厂适配器未初始化")

    def create_unified_data_downloader(self, catalog_service=None):
        """构建UnifiedDataDownloader实例

        Args:
            catalog_service: 可选的数据目录服务实例

        Returns:
            UnifiedDataDownloader实例
        """
        try:
            return self.adapter.create_service(
                'UnifiedDataDownloader',
                catalog_service=catalog_service
            )
        except Exception as e:
            self.logger.warning(f"无法创建UnifiedDataDownloader: {e}")
            return None

    def create_gap_analysis_service(self, catalog_service=None):
        """构建GapAnalysisService实例

        Args:
            catalog_service: 可选的数据目录服务实例

        Returns:
            GapAnalysisService实例
        """
        try:
            return self.adapter.create_service(
                'GapAnalysisService',
                catalog_service=catalog_service
            )
        except Exception as e:
            self.logger.warning(f"无法创建GapAnalysisService: {e}")
            return None

    def get_data_catalog_service(self):
        """获取数据目录服务实例

        Returns:
            数据目录服务实例或None
        """
        try:
            return self.adapter.create_service('IDataCatalogService')
        except Exception as e:
            self.logger.warning(f"无法获取IDataCatalogService: {e}")
            return None

    def get_market_env_judge(self, config=None):
        """获取市场环境判断服务实例

        Args:
            config: 可选的服务配置

        Returns:
            市场环境判断服务实例或None
        """
        try:
            from zinfra.di.market_env_factory import MarketEnvFactory
            factory = MarketEnvFactory()
            return factory.create_market_env_judge(config=config)
        except Exception as e:
            self.logger.warning(f"无法创建市场环境判断服务: {e}")
            return None


# 全局服务工厂实例
_factory = ServiceFactory()


def get_service_factory() -> ServiceFactory:
    """获取全局服务工厂"""
    return _factory


def get_factory() -> ServiceFactory:
    """获取全局服务工厂，保持兼容性"""
    return get_service_factory()


def create_unified_data_downloader(catalog_service=None):
    """便捷函数，构建UnifiedDataDownloader实例"""
    return get_service_factory().create_unified_data_downloader(catalog_service)


def create_gap_analysis_service(catalog_service=None):
    """便捷函数，构建GapAnalysisService实例"""
    return get_service_factory().create_gap_analysis_service(catalog_service)


def get_data_catalog_service():
    """便捷函数，获取数据目录服务实例"""
    return get_service_factory().get_data_catalog_service()


def get_market_env_judge(config=None):
    """便捷函数，获取市场环境判断服务实例"""
    return get_service_factory().get_market_env_judge(config=config)
