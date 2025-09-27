"""
SubPageComponent 依赖注入契约测试

验证所有 SubPageComponent 子类的依赖注入机制是否正确工作。
确保服务注册、获取和依赖验证功能的一致性。
"""
from unittest.mock import MagicMock

import pytest

from contracts.ui_components import ComponentMetadata, RenderContext, SubPageComponent
from ui.components.data_management.data_operations import DataOperationsComponent
from ui.components.data_management.data_overview import DataOverviewComponent
from ui.components.data_management.data_statistics import DataStatisticsComponent


class TestSubPageComponentDependencyInjection:
    """SubPageComponent 依赖注入契约测试"""

    def create_mock_render_context(self, services: dict = None) -> RenderContext:
        """创建模拟的 RenderContext"""
        if services is None:
            services = {}
        
        return RenderContext(
            page_name="test_page",
            tab_name="test_tab",
            user_permissions=["read", "write"],
            session_data=services
        )

    def test_data_operations_component_dependency_injection(self) -> None:
        """测试 DataOperationsComponent 的依赖注入"""
        # 准备模拟服务
        mock_data_adapter = MagicMock()
        mock_refresh_manager = MagicMock()
        
        services = {
            "data_adapter": mock_data_adapter,
            "refresh_manager": mock_refresh_manager
        }
        
        context = self.create_mock_render_context(services)
        
        # 创建组件实例
        component = DataOperationsComponent(context)
        
        # 验证服务注入
        assert component.get_service("data_adapter") is mock_data_adapter
        assert component.get_service("refresh_manager") is mock_refresh_manager
        
        # 验证依赖验证
        assert component.validate_dependencies() is True

    def test_data_overview_component_dependency_injection(self) -> None:
        """测试 DataOverviewComponent 的依赖注入"""
        # 准备模拟服务
        mock_catalog_ui_service = MagicMock()
        mock_catalog_display = MagicMock()
        
        services = {
            "catalog_ui_service": mock_catalog_ui_service,
            "catalog_display": mock_catalog_display
        }
        
        context = self.create_mock_render_context(services)
        
        # 创建组件实例
        component = DataOverviewComponent(context)
        
        # 验证服务注入
        assert component.get_service("catalog_ui_service") is mock_catalog_ui_service
        assert component.get_service("catalog_display") is mock_catalog_display
        
        # 验证依赖验证
        assert component.validate_dependencies() is True

    def test_data_statistics_component_dependency_injection(self) -> None:
        """测试 DataStatisticsComponent 的依赖注入"""
        # 准备模拟服务
        mock_config_manager = MagicMock()
        mock_logger = MagicMock()
        
        services = {
            "config_manager": mock_config_manager,
            "logger": mock_logger
        }
        
        context = self.create_mock_render_context(services)
        
        # 创建组件实例
        component = DataStatisticsComponent(context)
        
        # 验证服务注入
        assert component.get_service("config_manager") is mock_config_manager
        assert component.get_service("logger") is mock_logger
        
        # 验证依赖验证
        assert component.validate_dependencies() is True

    def test_component_without_context_initialization(self) -> None:
        """测试组件在没有上下文时的初始化"""
        # 测试所有组件都能在没有上下文时正常初始化
        components = [
            DataOperationsComponent(),
            DataOverviewComponent(),
            DataStatisticsComponent()
        ]
        
        for component in components:
            # 验证组件正常创建
            assert isinstance(component, SubPageComponent)
            assert component.metadata is not None
            assert component.status is not None
            
            # 验证依赖验证失败（因为没有注入服务）
            assert component.validate_dependencies() is False

    def test_component_with_empty_context(self) -> None:
        """测试组件在空上下文时的行为"""
        empty_context = self.create_mock_render_context({})
        
        components = [
            DataOperationsComponent(empty_context),
            DataOverviewComponent(empty_context),
            DataStatisticsComponent(empty_context)
        ]
        
        for component in components:
            # 验证组件正常创建
            assert isinstance(component, SubPageComponent)
            
            # 验证依赖验证失败（因为没有必需的服务）
            assert component.validate_dependencies() is False

    def test_component_with_partial_services(self) -> None:
        """测试组件在部分服务可用时的行为"""
        # 只提供部分服务
        partial_services = {
            "data_adapter": MagicMock(),
            "catalog_ui_service": MagicMock(),
            "config_manager": MagicMock()
        }
        
        context = self.create_mock_render_context(partial_services)
        
        # DataOperationsComponent 缺少 refresh_manager
        ops_component = DataOperationsComponent(context)
        assert ops_component.get_service("data_adapter") is not None
        
        # 测试获取不存在的服务会抛出 KeyError
        with pytest.raises(KeyError, match="Service 'refresh_manager' not registered"):
            ops_component.get_service("refresh_manager")
        
        # DataOverviewComponent 缺少 catalog_display
        overview_component = DataOverviewComponent(context)
        assert overview_component.get_service("catalog_ui_service") is not None
        
        with pytest.raises(KeyError, match="Service 'catalog_display' not registered"):
            overview_component.get_service("catalog_display")
        
        # DataStatisticsComponent 缺少 logger
        stats_component = DataStatisticsComponent(context)
        assert stats_component.get_service("config_manager") is not None
        
        with pytest.raises(KeyError, match="Service 'logger' not registered"):
            stats_component.get_service("logger")

    def test_component_error_handling(self) -> None:
        """测试组件错误处理机制"""
        # 创建一个会抛出异常的上下文
        context = RenderContext(
            page_name="test_page",
            session_data={}  # 使用空字典而不是None
        )
        
        # 组件应该能够处理这种情况而不崩溃
        component = DataOperationsComponent(context)
        assert isinstance(component, SubPageComponent)
        assert component.validate_dependencies() is False

    def test_component_metadata_consistency(self) -> None:
        """测试组件元数据一致性"""
        components = [
            (DataOperationsComponent(), ["data_adapter", "refresh_manager"]),
            (DataOverviewComponent(), ["catalog_ui_service", "catalog_display"]),
            (DataStatisticsComponent(), ["config_manager", "logger"])
        ]
        
        for component, expected_deps in components:
            # 验证元数据存在且格式正确
            assert component.metadata is not None
            assert isinstance(component.metadata, ComponentMetadata)
            assert component.metadata.name is not None
            assert component.metadata.display_name is not None
            assert component.metadata.description is not None
            
            # 验证依赖声明与实际需求一致
            assert set(component.metadata.dependencies) == set(expected_deps)

    def test_render_context_contract(self) -> None:
        """测试RenderContext契约"""
        # 创建带有空session_data的RenderContext
        context = RenderContext(
            page_name="test_page",
            session_data={}  # 使用空字典而不是None
        )
        assert context.page_name == "test_page"
        assert context.tab_name is None
        assert context.user_permissions == []
        assert context.session_data == {}
        
        # 测试完整字段
        full_context = RenderContext(
            page_name="data_management",
            tab_name="operations",
            user_permissions=["admin"],
            session_data={"test_service": MagicMock()}
        )
        assert full_context.page_name == "data_management"
        assert full_context.tab_name == "operations"
        assert full_context.user_permissions == ["admin"]
        assert "test_service" in full_context.session_data

    def test_component_activation_contract(self) -> None:
        """测试组件激活契约"""
        # 提供所有必需的服务
        full_services = {
            "data_adapter": MagicMock(),
            "refresh_manager": MagicMock(),
            "catalog_ui_service": MagicMock(),
            "catalog_display": MagicMock(),
            "config_manager": MagicMock(),
            "logger": MagicMock()
        }
        
        context = self.create_mock_render_context(full_services)
        
        # 测试 DataOperationsComponent
        from contracts.ui_components import ComponentStatus
        ops_component = DataOperationsComponent(context)
        assert ops_component.status == ComponentStatus.INACTIVE
        assert ops_component.activate() is True
        assert ops_component.status == ComponentStatus.ACTIVE
        
        # 测试 DataOverviewComponent
        overview_component = DataOverviewComponent(context)
        assert overview_component.status == ComponentStatus.INACTIVE
        assert overview_component.activate() is True
        assert overview_component.status == ComponentStatus.ACTIVE
        
        # 测试 DataStatisticsComponent
        stats_component = DataStatisticsComponent(context)
        assert stats_component.status == ComponentStatus.INACTIVE
        assert stats_component.activate() is True
        assert stats_component.status == ComponentStatus.ACTIVE
        
        # 验证去激活功能
        ops_component.deactivate()
        assert ops_component.status == ComponentStatus.INACTIVE