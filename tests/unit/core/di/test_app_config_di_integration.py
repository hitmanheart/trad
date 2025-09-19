#!/usr/bin/env python3
"""
AppConfig DI集成单元测试

测试AppConfig与ServiceContainer的集成功能，包括：
1. DI模式开关控制
2. Catalog服务注册和解析
3. 回退机制验证
4. 服务工厂函数测试

Author: AI Assistant
Date: 2025-01-15
"""

from unittest.mock import Mock, patch

import pytest

from core.app_config import AppConfig
from core.di.service_container import ServiceContainer


class TestAppConfigDIIntegration:
    """AppConfig DI集成测试"""

    def setup_method(self):
        """测试前置设置"""
        self.container = ServiceContainer()
        self.app_config = AppConfig(container=self.container)

    def test_di_mode_control(self):
        """测试DI模式开关控制"""
        # 默认启用
        assert self.app_config.is_di_enabled is True
        assert self.app_config.is_catalog_di_enabled is True

        # 禁用DI模式
        self.app_config.enable_di_mode(False)
        assert self.app_config.is_di_enabled is False

        # 禁用Catalog DI
        self.app_config.enable_catalog_di(False)
        assert self.app_config.is_catalog_di_enabled is False

        # 重新启用
        self.app_config.enable_di_mode(True)
        self.app_config.enable_catalog_di(True)
        assert self.app_config.is_di_enabled is True
        assert self.app_config.is_catalog_di_enabled is True

    def test_catalog_service_registration(self):
        """测试Catalog服务注册"""
        # 注册服务
        self.app_config.register_catalog_services_with_di()

        # 验证服务已注册
        from core.data.catalog_service import CatalogService
        from core.data.unified_data_access_service import UnifiedDataAccessService
        from services.gap_analysis_service import GapAnalysisService
        from ui.services.catalog_ui_data_service import CatalogUIDataService

        assert self.container.is_registered(CatalogService)
        assert self.container.is_registered(UnifiedDataAccessService)
        assert self.container.is_registered(GapAnalysisService)
        assert self.container.is_registered(CatalogUIDataService)

    def test_catalog_service_resolution(self):
        """测试Catalog服务解析"""
        # 通过DI获取服务
        catalog_service = self.app_config.get_catalog_service()

        from core.data.catalog_service import CatalogService

        assert isinstance(catalog_service, CatalogService)

    def test_unified_data_access_service_resolution(self):
        """测试UnifiedDataAccessService解析"""
        # 通过DI获取服务
        unified_service = self.app_config.get_unified_data_access_service()

        from core.data.unified_data_access_service import UnifiedDataAccessService

        assert isinstance(unified_service, UnifiedDataAccessService)

    def test_gap_analysis_service_resolution(self):
        """测试GapAnalysisService解析"""
        # 通过DI获取服务
        gap_service = self.app_config.get_gap_analysis_service()

        from services.gap_analysis_service import GapAnalysisService

        assert isinstance(gap_service, GapAnalysisService)

    def test_di_disabled_fallback(self):
        """测试DI禁用时的回退机制"""
        # 禁用DI模式
        self.app_config.enable_di_mode(False)

        # 获取服务应该回退到直接实例化
        catalog_service = self.app_config.get_catalog_service()

        from core.data.catalog_service import CatalogService

        assert isinstance(catalog_service, CatalogService)

    def test_catalog_di_disabled_fallback(self):
        """测试Catalog DI禁用时的回退机制"""
        # 禁用Catalog DI
        self.app_config.enable_catalog_di(False)

        # 获取服务应该回退到直接实例化
        catalog_service = self.app_config.get_catalog_service()

        from core.data.catalog_service import CatalogService

        assert isinstance(catalog_service, CatalogService)

    def test_registration_skip_when_disabled(self):
        """测试DI禁用时跳过注册"""
        # 禁用DI模式
        self.app_config.enable_di_mode(False)

        # 尝试注册服务
        self.app_config.register_catalog_services_with_di()

        # 验证服务未注册
        from core.data.catalog_service import CatalogService

        assert not self.container.is_registered(CatalogService)

    def test_container_property(self):
        """测试容器属性访问"""
        container = self.app_config.container
        assert isinstance(container, ServiceContainer)
        assert container is self.container

    def test_registration_error_handling(self):
        """测试注册过程中的错误处理"""
        # 模拟导入错误 - 通过修改sys.modules
        import sys

        original_module = sys.modules.get("core.data.catalog_service")

        try:
            # 临时移除模块
            if "core.data.catalog_service" in sys.modules:
                del sys.modules["core.data.catalog_service"]

            # 创建一个会抛出ImportError的模块
            class MockModule:
                def __getattr__(self, name):
                    if name == "CatalogService":
                        raise ImportError("Mock import error")
                    raise AttributeError(f"module has no attribute '{name}'")

            sys.modules["core.data.catalog_service"] = MockModule()

            with pytest.raises(ImportError):
                self.app_config.register_catalog_services_with_di()

        finally:
            # 恢复原始模块
            if original_module is not None:
                sys.modules["core.data.catalog_service"] = original_module
            elif "core.data.catalog_service" in sys.modules:
                del sys.modules["core.data.catalog_service"]

    @patch("core.app_config.logger")
    @patch("core.app_config.get_initialized_container")
    def test_service_resolution_error_fallback(self, mock_get_container, mock_logger):
        """测试服务解析错误时的回退机制"""
        # 模拟DI容器的get方法失败
        mock_container = Mock()
        mock_container.get.side_effect = ValueError("Mock DI container error")
        mock_get_container.return_value = mock_container

        # 应该回退到直接实例化
        catalog_service = self.app_config.get_catalog_service()

        from core.data.catalog_service import CatalogService

        # 由于系统使用了统一适配器，检查是否为CatalogService或其兼容接口
        assert isinstance(catalog_service, CatalogService) or hasattr(
            catalog_service, "get_catalog_fingerprint"
        )

        # 验证警告日志
        mock_logger.warning.assert_called()

    def test_catalog_ui_data_service_factory(self):
        """测试CatalogUIDataService工厂函数"""
        # 注册服务
        self.app_config.register_catalog_services_with_di()

        # 解析CatalogUIDataService
        from ui.services.catalog_ui_data_service import CatalogUIDataService

        ui_service = self.container.resolve(CatalogUIDataService)

        assert isinstance(ui_service, CatalogUIDataService)

    def test_service_singleton_behavior(self):
        """测试服务单例行为"""
        # 获取两次相同服务
        service1 = self.app_config.get_catalog_service()
        service2 = self.app_config.get_catalog_service()

        # 通过DI获取的服务应该是同一个实例（单例）
        if self.app_config.is_di_enabled and self.app_config.is_catalog_di_enabled:
            assert service1 is service2
