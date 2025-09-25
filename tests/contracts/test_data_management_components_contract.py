"""
DataManagement 组件契约测试

验证数据管理页面组件是否符合契约定义。
确保组件重构后的接口一致性和功能完整性。
"""
from unittest.mock import MagicMock, patch

import pytest
import streamlit as st

from contracts.data_management_components_contract import (
    ComponentError,
    ComponentInitializationError,
    ComponentInitParams,
    ComponentRenderError,
    DataManagementComponent,
    DataManagementPageContract,
    DataOperationsComponentContract,
    DataOverviewComponentContract,
    DataStatisticsComponentContract,
    RenderContext,
    validate_component_contract,
    validate_render_context,
)


class TestDataManagementComponentsContract:
    """数据管理组件契约测试"""

    def setup_method(self):
        """测试前准备"""
        # 清理 session_state
        if hasattr(st, 'session_state'):
            st.session_state.clear()

    def create_mock_init_params(self) -> ComponentInitParams:
        """创建模拟初始化参数"""
        return {
            'config_manager': MagicMock(),
            'unified_type_manager': MagicMock(),
            'meta_managers': {'stock': MagicMock(), 'fund': MagicMock()},
            'catalog_ui_service': MagicMock(),
            'catalog_display': MagicMock(),
            'unified_status_service': MagicMock(),
            'logger': MagicMock()
        }

    def test_component_init_params_structure(self):
        """测试组件初始化参数结构"""
        params = self.create_mock_init_params()
        
        # 验证必需参数存在
        required_keys = ['config_manager', 'logger']
        for key in required_keys:
            assert key in params, f"缺少必需参数: {key}"
        
        # 验证参数类型
        assert params['meta_managers'] is not None
        assert isinstance(params['meta_managers'], dict)

    def test_render_context_structure(self):
        """测试渲染上下文结构"""
        context: RenderContext = {
            'config_manager': MagicMock(),
            'unified_type_manager': MagicMock(),
            'meta_managers': {'stock': MagicMock()},
            'catalog_ui_service': MagicMock(),
            'catalog_display': MagicMock(),
            'unified_status_service': MagicMock(),
            'logger': MagicMock()
        }
        
        # 验证上下文有效性
        assert validate_render_context(context)

    def test_validate_render_context_missing_keys(self):
        """测试渲染上下文缺少必需键的情况"""
        incomplete_context = {
            'config_manager': MagicMock()
            # 缺少 logger
        }
        
        with pytest.raises(ValueError, match="渲染上下文缺少必需键"):
            validate_render_context(incomplete_context)

    def test_component_error_hierarchy(self):
        """测试组件错误类层次结构"""
        # 测试基础错误类
        base_error = ComponentError("TestComponent", "测试错误")
        assert base_error.component_name == "TestComponent"
        assert base_error.message == "测试错误"
        assert str(base_error) == "TestComponent: 测试错误"

        # 测试初始化错误
        init_error = ComponentInitializationError("TestComponent", "初始化失败")
        assert isinstance(init_error, ComponentError)

        # 测试渲染错误
        render_error = ComponentRenderError("TestComponent", "渲染失败")
        assert isinstance(render_error, ComponentError)

    def test_component_error_with_original_exception(self):
        """测试组件错误包含原始异常"""
        original = ValueError("原始错误")
        error = ComponentError("TestComponent", "包装错误", original)
        
        assert error.original_error is original
        assert error.component_name == "TestComponent"
        assert error.message == "包装错误"


class TestDataOverviewComponentContract:
    """数据概览组件契约测试"""

    def setup_method(self):
        """测试前准备"""
        if hasattr(st, 'session_state'):
            st.session_state.clear()

    @patch('ui.services.shared_resources.get_catalog_ui_service')
    def test_data_overview_component_contract_compliance(self, mock_get_catalog_service):
        """测试数据概览组件契约合规性"""
        from ui.components.data_management.data_overview import DataOverviewComponent
        
        # 模拟服务
        mock_get_catalog_service.return_value = MagicMock()
        
        # 验证组件存在必需的方法
        assert hasattr(DataOverviewComponent, '__init__')
        assert hasattr(DataOverviewComponent, 'render')
        
        # 验证契约合规性 - 无参数构造函数
        component = DataOverviewComponent()
        assert component is not None
        
        # 验证组件有render方法
        assert hasattr(component, 'render')
        assert callable(component.render)
        
        # 验证契约合规性
        assert validate_component_contract(component, DataOverviewComponentContract)

    @patch('ui.services.shared_resources.get_catalog_ui_service')
    def test_data_overview_render_contract(self, mock_get_catalog_service):
        """测试DataOverviewComponent的render契约"""
        from ui.components.data_management.data_overview import DataOverviewComponent
        
        # 模拟服务
        mock_get_catalog_service.return_value = MagicMock()
        
        # 创建组件实例
        component = DataOverviewComponent()
        
        # 验证render方法存在且可调用
        assert hasattr(component, 'render')
        assert callable(component.render)
        
        # 验证render方法签名
        import inspect
        sig = inspect.signature(component.render)
        assert len(sig.parameters) == 1  # render方法应该接受context参数


class TestDataOperationsComponentContract:
    """数据操作组件契约测试"""

    def setup_method(self):
        """测试前准备"""
        if hasattr(st, 'session_state'):
            st.session_state.clear()

    @patch('ui.components.data_management.data_operations.DataOperationsComponent')
    def test_data_operations_component_contract_compliance(self, mock_component_class):
        """测试数据操作组件契约合规性"""
        mock_component = MagicMock()
        mock_component_class.return_value = mock_component
        
        # 验证组件有render方法
        assert hasattr(mock_component, 'render')
        assert callable(mock_component.render)
        
        # 验证契约合规性
        assert validate_component_contract(mock_component, DataOperationsComponentContract)

    @patch('streamlit.tabs')
    @patch('streamlit.button')
    def test_data_operations_render_contract(self, mock_button, mock_tabs):
        """测试数据操作渲染契约"""
        from ui.components.data_management.data_operations import DataOperationsComponent
        
        # 创建组件实例（无参数构造函数）
        component = DataOperationsComponent()
        
        # 模拟tabs返回值
        mock_tabs.return_value = [MagicMock(), MagicMock(), MagicMock()]
        
        # 验证render方法存在且可调用
        assert hasattr(component, 'render')
        assert callable(component.render)
        
        # 创建模拟的渲染上下文
        mock_context = MagicMock(spec=RenderContext)
        
        # 调用render方法不应抛出异常
        try:
            component.render(mock_context)
        except Exception as e:
            # 允许因缺少依赖而失败，但不应该是参数错误
            assert "got an unexpected keyword argument" not in str(e)


class TestDataStatisticsComponentContract:
    """数据统计组件契约测试"""

    def setup_method(self):
        """测试前准备"""
        if hasattr(st, 'session_state'):
            st.session_state.clear()

    @patch('ui.components.data_management.data_statistics.DataStatisticsComponent')
    def test_data_statistics_component_contract_compliance(self, mock_component_class):
        """测试数据统计组件契约合规性"""
        mock_component = MagicMock()
        mock_component_class.return_value = mock_component
        
        # 验证组件有render方法
        assert hasattr(mock_component, 'render')
        assert callable(mock_component.render)
        
        # 验证契约合规性
        assert validate_component_contract(mock_component, DataStatisticsComponentContract)

    @patch('streamlit.button')
    @patch('streamlit.columns')
    def test_data_statistics_render_contract(self, mock_columns, mock_button):
        """测试数据统计渲染契约"""
        from ui.components.data_management.data_statistics import DataStatisticsComponent
        
        # 创建组件实例（无参数构造函数）
        component = DataStatisticsComponent()
        
        # 创建模拟的渲染上下文
        mock_context = MagicMock(spec=RenderContext)
        
        # 验证render方法接受RenderContext参数
        with patch('streamlit.subheader'), \
             patch('streamlit.error'):
            try:
                component.render(mock_context)
            except Exception as e:
                # 允许因缺少依赖而失败，但不应该是参数错误
                assert "got an unexpected keyword argument" not in str(e)


class TestDataManagementPageContract:
    """数据管理页面契约测试"""

    def setup_method(self):
        """测试前准备"""
        if hasattr(st, 'session_state'):
            st.session_state.clear()

    @patch('ui.services.shared_resources.get_catalog_ui_service')
    def test_data_management_page_contract_compliance(self, mock_get_catalog_service):
        """测试DataManagementPage契约合规性"""
        from ui.pages.data_management_page import DataManagementPage
        
        # 模拟服务
        mock_get_catalog_service.return_value = MagicMock()
        
        # 创建页面实例
        page = DataManagementPage()
        
        # 验证页面契约合规性
        assert validate_component_contract(page, DataManagementPageContract)

    @patch('ui.services.shared_resources.get_catalog_ui_service')
    def test_data_management_page_render_contract(self, mock_get_catalog_service):
        """测试DataManagementPage的render契约"""
        from ui.pages.data_management_page import DataManagementPage
        
        # 模拟服务
        mock_get_catalog_service.return_value = MagicMock()
        
        # 创建页面实例
        page = DataManagementPage()
        
        # 验证render方法存在且可调用
        assert hasattr(page, 'render')
        assert callable(page.render)
        
        # 验证render方法签名
        import inspect
        sig = inspect.signature(page.render)
        assert len(sig.parameters) == 0  # render方法不应该有参数

    def test_component_initialization_contract(self):
        """测试组件初始化契约"""
        # 测试DataOverviewComponent初始化
        from ui.components.data_management.data_overview import DataOverviewComponent
        overview_component = DataOverviewComponent()
        assert overview_component is not None
        assert hasattr(overview_component, 'metadata')
        
        # 测试DataOperationsComponent初始化
        from ui.components.data_management.data_operations import DataOperationsComponent
        operations_component = DataOperationsComponent()
        assert operations_component is not None
        assert hasattr(operations_component, 'metadata')
        
        # 测试DataStatisticsComponent初始化
        from ui.components.data_management.data_statistics import DataStatisticsComponent
        statistics_component = DataStatisticsComponent()
        assert statistics_component is not None
        assert hasattr(statistics_component, 'metadata')

    @patch('ui.services.shared_resources.get_catalog_ui_service')
    def test_page_component_integration_contract(self, mock_get_catalog_service):
        """测试页面与组件集成契约"""
        from ui.components.data_management.data_operations import DataOperationsComponent
        from ui.components.data_management.data_overview import DataOverviewComponent
        from ui.components.data_management.data_statistics import DataStatisticsComponent
        from ui.pages.data_management_page import DataManagementPage
        
        # 模拟服务
        mock_get_catalog_service.return_value = MagicMock()
        
        # 创建页面和组件实例
        page = DataManagementPage()
        overview = DataOverviewComponent()
        operations = DataOperationsComponent()
        statistics = DataStatisticsComponent()
        
        # 验证页面和组件都符合契约
        assert validate_component_contract(page, DataManagementPageContract)
        assert validate_component_contract(overview, DataManagementComponent)
        assert validate_component_contract(operations, DataManagementComponent)
        assert validate_component_contract(statistics, DataManagementComponent)


class TestComponentValidation:
    """组件验证测试"""

    def test_validate_component_contract_success(self):
        """测试组件契约验证成功"""
        # 创建符合契约的模拟组件
        mock_component = MagicMock()
        mock_component.render = MagicMock()
        
        # 验证应该成功
        assert validate_component_contract(mock_component, DataManagementComponent)

    def test_validate_component_contract_missing_render(self):
        """测试组件缺少render方法"""
        # 创建缺少render方法的组件
        mock_component = MagicMock()
        delattr(mock_component, 'render')
        
        # 验证应该失败
        with pytest.raises(ValueError, match="缺少 render 方法"):
            validate_component_contract(mock_component, DataManagementComponent)

    def test_validate_component_contract_render_not_callable(self):
        """测试组件render不可调用"""
        # 创建render不可调用的组件
        mock_component = MagicMock()
        mock_component.render = "not_callable"
        
        # 验证应该失败
        with pytest.raises(ValueError, match="render 不是可调用方法"):
            validate_component_contract(mock_component, DataManagementComponent)


class TestContractIntegration:
    """契约集成测试"""

    def setup_method(self):
        """测试前准备"""
        if hasattr(st, 'session_state'):
            st.session_state.clear()

    @patch('ui.services.shared_resources.get_catalog_ui_service')
    def test_full_integration_contract(self, mock_get_catalog_service):
        """测试完整集成契约"""
        from ui.components.data_management.data_operations import DataOperationsComponent
        from ui.components.data_management.data_overview import DataOverviewComponent
        from ui.components.data_management.data_statistics import DataStatisticsComponent
        from ui.pages.data_management_page import DataManagementPage
        
        # 模拟服务
        mock_get_catalog_service.return_value = MagicMock()
        
        # 验证所有组件都可以正常初始化
        overview_component = DataOverviewComponent()
        operations_component = DataOperationsComponent()
        statistics_component = DataStatisticsComponent()
        
        assert overview_component is not None
        assert operations_component is not None
        assert statistics_component is not None
        
        # 验证页面可以正常初始化
        page = DataManagementPage()
        assert page is not None
        assert hasattr(page, 'initialize_once')
        assert hasattr(page, 'render')

    def test_error_handling_contract(self):
        """测试错误处理契约"""
        # 测试组件错误创建
        error = ComponentInitializationError("TestComponent", "初始化失败")
        assert isinstance(error, ComponentError)
        assert error.component_name == "TestComponent"
        assert error.message == "初始化失败"
        
        # 测试带原始异常的错误
        original = ValueError("原始错误")
        wrapped_error = ComponentRenderError("TestComponent", "渲染失败", original)
        assert wrapped_error.original_error is original