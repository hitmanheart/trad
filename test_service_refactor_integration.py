"""服务层重构集成测试

验证UnifiedDataDownloader和GapAnalysisService的依赖注入重构是否正确。
"""

from unittest.mock import Mock, patch

import pytest

from core.di import (
    create_gap_analysis_service,
    create_unified_data_downloader,
    get_container,
    get_data_catalog_service,
)
from core.di.bootstrap import initialize_services
from core.interfaces.data_catalog_service import IDataCatalogService


class TestServiceRefactorIntegration:
    """服务层重构集成测试"""

    def setup_method(self):
        """测试前准备"""
        # 清空容器
        container = get_container()
        container.clear()

        # 初始化服务
        initialize_services()

    def test_container_initialization(self):
        """测试容器初始化"""
        container = get_container()

        # 验证数据目录服务已注册
        assert container.has(IDataCatalogService)

        # 验证可以获取服务实例
        catalog_service = container.get(IDataCatalogService)
        assert catalog_service is not None
        assert isinstance(catalog_service, IDataCatalogService)

    def test_unified_data_downloader_dependency_injection(self):
        """测试UnifiedDataDownloader依赖注入"""
        # 创建mock服务
        mock_catalog_service = Mock(spec=IDataCatalogService)
        mock_catalog_service.get_catalog_fingerprint.return_value = "test_fingerprint"

        # 使用依赖注入创建实例
        downloader = create_unified_data_downloader(catalog_service=mock_catalog_service)

        # 验证依赖注入成功
        assert downloader is not None
        assert downloader.catalog_service == mock_catalog_service

    def test_unified_data_downloader_default_service(self):
        """测试UnifiedDataDownloader使用默认服务"""
        # 不提供catalog_service，使用默认服务
        downloader = create_unified_data_downloader()

        # 验证使用了默认服务
        assert downloader is not None
        assert downloader.catalog_service is not None
        assert isinstance(downloader.catalog_service, IDataCatalogService)

    def test_gap_analysis_service_dependency_injection(self):
        """测试GapAnalysisService依赖注入"""
        # 创建mock服务
        mock_catalog_service = Mock(spec=IDataCatalogService)
        mock_catalog_service.get_symbol_coverage.return_value = {}

        # 使用依赖注入创建实例
        gap_service = create_gap_analysis_service(catalog_service=mock_catalog_service)

        # 验证依赖注入成功
        assert gap_service is not None
        assert gap_service.catalog_service == mock_catalog_service

    def test_gap_analysis_service_default_service(self):
        """测试GapAnalysisService使用默认服务"""
        # 不提供catalog_service，使用默认服务
        gap_service = create_gap_analysis_service()

        # 验证使用了默认服务
        assert gap_service is not None
        assert gap_service.catalog_service is not None
        assert isinstance(gap_service.catalog_service, IDataCatalogService)

    def test_service_factory_integration(self):
        """测试服务工厂集成"""
        # 获取数据目录服务
        catalog_service = get_data_catalog_service()
        assert catalog_service is not None

        # 使用相同的服务创建多个实例
        downloader1 = create_unified_data_downloader(catalog_service)
        downloader2 = create_unified_data_downloader(catalog_service)
        gap_service = create_gap_analysis_service(catalog_service)

        # 验证都使用了相同的catalog_service
        assert downloader1.catalog_service == catalog_service
        assert downloader2.catalog_service == catalog_service
        assert gap_service.catalog_service == catalog_service

    @patch("core.data.unified_data_access_service.UnifiedDataAccessService")
    def test_backward_compatibility(self, mock_unified_service):
        """测试向后兼容性"""
        # 模拟统一数据访问服务
        mock_service_instance = Mock()
        mock_unified_service.return_value = mock_service_instance

        # 创建服务实例（不提供catalog_service）
        downloader = create_unified_data_downloader()
        gap_service = create_gap_analysis_service()

        # 验证向后兼容性
        assert downloader is not None
        assert gap_service is not None

        # 验证使用了统一适配器（实际使用的是UnifiedCatalogAdapter）
        from core.data.unified_catalog_adapter import UnifiedCatalogAdapter

        assert isinstance(downloader.catalog_service, UnifiedCatalogAdapter)
        assert isinstance(gap_service.catalog_service, UnifiedCatalogAdapter)

    def test_migration_mode_configuration(self):
        """测试迁移模式配置"""
        # 测试不同的迁移模式配置
        with patch.object(
            create_unified_data_downloader().__class__, "get_config_value", return_value="enabled"
        ):
            downloader = create_unified_data_downloader()
            # 在迁移模式下应该使用统一数据访问服务
            assert downloader.catalog_service is not None

    def test_error_handling(self):
        """测试错误处理"""
        # 测试在服务创建失败时的错误处理
        with patch(
            "core.data.unified_data_access_service.UnifiedDataAccessService",
            side_effect=Exception("Service creation failed"),
        ):
            # 应该能够优雅地处理错误
            create_unified_data_downloader()
            # 可能会使用fallback服务或返回None
            # 具体行为取决于实现


if __name__ == "__main__":
    # 运行测试
    pytest.main([__file__, "-v"])
