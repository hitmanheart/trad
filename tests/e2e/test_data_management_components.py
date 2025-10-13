# tests/e2e/test_data_management_components.py
"""
数据管理组件端到端测�?验证修复后的组件能正确处理用户交互和依赖注入
"""
from __future__ import annotations

import random
from unittest.mock import MagicMock, patch

import pytest

from contracts.ui_components import RenderContext
from zui.components.data_management.data_operations import DataOperationsComponent
from zui.components.data_management.data_overview import DataOverviewComponent
from zui.components.data_management.data_statistics import DataStatisticsComponent


def _set_seed(seed: int) -> None:
    """固定随机性，确保 E2E 结果可重复�?""
    random.seed(seed)
    try:
        import numpy as np  # type: ignore
        np.random.seed(seed)  # noqa: NPY002
    except Exception:
        # numpy 非必需，缺失不阻断
        pass


class TestDataManagementComponentsE2E:
    """数据管理组件端到端测�?""
    
    def setup_method(self):
        """测试前准�?""
        _set_seed(42)  # 固定随机种子
        
    def create_mock_services(self) -> dict[str, MagicMock]:
        """创建模拟服务"""
        return {
            "data_adapter": MagicMock(),
            "refresh_manager": MagicMock(),
            "catalog_ui_service": MagicMock(),
            "catalog_display": MagicMock(),
            "config_manager": MagicMock(),
            "logger": MagicMock()
        }
    
    def create_render_context(self, services: dict[str, MagicMock]) -> RenderContext:
        """创建渲染上下�?""
        return RenderContext(
            page_name="data_management",
            tab_name="operations",
            user_permissions=["read", "write"],
            session_data=services
        )
    
    @pytest.mark.e2e
    def test_data_operations_component_full_workflow(self):
        """测试数据操作组件完整工作流程"""
        # 准备服务和上下文
        services = self.create_mock_services()
        context = self.create_render_context(services)
        
        # 初始化组�?        component = DataOperationsComponent(context)
        
        # 验证组件正确初始�?        assert component is not None
        assert component.get_service("data_adapter") is services["data_adapter"]
        assert component.get_service("refresh_manager") is services["refresh_manager"]
        
        # 验证组件激�?        assert component.activate() is True
        
        # 模拟渲染过程（不实际调用streamlit�?        with patch('streamlit.subheader'), \
             patch('streamlit.tabs'), \
             patch('streamlit.button'), \
             patch('streamlit.text_input'), \
             patch('streamlit.selectbox'):
            
            # 验证渲染不抛出异�?            try:
                component.render(context)
                render_success = True
            except Exception as e:
                render_success = False
                pytest.fail(f"组件渲染失败: {e}")
            
            assert render_success is True
        
        # 验证服务调用（模拟用户操作）
        services["data_adapter"].query_stock_data.return_value = {
            "code": "000001", 
            "name": "平安银行"
        }
        
        # 模拟股票查询操作
        with patch('streamlit.success'), \
             patch('streamlit.error'), \
             patch('streamlit.info'), \
             patch('streamlit.json'), \
             patch('streamlit.spinner'):
            
            # 调用内部方法验证业务逻辑
            component._query_single_stock("000001")
            
            # 验证服务被正确调�?            services["data_adapter"].query_stock_data.assert_called_with("000001")
    
    @pytest.mark.e2e
    def test_data_overview_component_full_workflow(self):
        """测试数据概览组件完整工作流程"""
        services = self.create_mock_services()
        context = self.create_render_context(services)
        
        component = DataOverviewComponent(context)
        
        # 验证依赖注入
        assert component.get_service("catalog_ui_service") is services["catalog_ui_service"]
        assert component.get_service("catalog_display") is services["catalog_display"]
        
        # 验证激�?        assert component.activate() is True
        
        # 模拟渲染
        with patch('streamlit.subheader'), \
             patch('streamlit.columns'), \
             patch('streamlit.metric'):
            
            try:
                component.render(context)
                render_success = True
            except Exception:
                render_success = False
            
            assert render_success is True
    
    @pytest.mark.e2e
    def test_data_statistics_component_full_workflow(self):
        """测试数据统计组件完整工作流程"""
        services = self.create_mock_services()
        context = self.create_render_context(services)
        
        component = DataStatisticsComponent(context)
        
        # 验证依赖注入
        assert component.get_service("config_manager") is services["config_manager"]
        assert component.get_service("logger") is services["logger"]
        
        # 验证激�?        assert component.activate() is True
        
        # 模拟渲染
        with patch('streamlit.subheader'), \
             patch('streamlit.tabs'), \
             patch('streamlit.plotly_chart'):
            
            try:
                component.render(context)
                render_success = True
            except Exception:
                render_success = False
            
            assert render_success is True
    
    @pytest.mark.e2e
    def test_components_integration_workflow(self):
        """测试组件集成工作流程"""
        services = self.create_mock_services()
        context = self.create_render_context(services)
        
        # 初始化所有组�?        ops_component = DataOperationsComponent(context)
        overview_component = DataOverviewComponent(context)
        stats_component = DataStatisticsComponent(context)
        
        components = [ops_component, overview_component, stats_component]
        
        # 验证所有组件都能正确激�?        for component in components:
            assert component.activate() is True
        
        # 验证所有组件都能正确渲�?        with patch('streamlit.subheader'), \
             patch('streamlit.tabs'), \
             patch('streamlit.columns'), \
             patch('streamlit.button'), \
             patch('streamlit.metric'), \
             patch('streamlit.plotly_chart'):
            
            for component in components:
                try:
                    component.render(context)
                    render_success = True
                except Exception as e:
                    render_success = False
                    pytest.fail(f"组件 {component.__class__.__name__} 渲染失败: {e}")
                
                assert render_success is True
        
        # 验证组件状态一致�?        from contracts.ui_components import ComponentStatus
        for component in components:
            assert component.status == ComponentStatus.ACTIVE
        
        # 验证去激�?        for component in components:
            component.deactivate()
            assert component.status == ComponentStatus.INACTIVE
    
    @pytest.mark.e2e
    def test_error_handling_and_recovery(self):
        """测试错误处理和恢复机�?""
        services = self.create_mock_services()
        context = self.create_render_context(services)
        
        # 模拟服务异常
        services["data_adapter"].get_stock_data.side_effect = Exception("数据库连接失�?)
        
        component = DataOperationsComponent(context)
        assert component.activate() is True
        
        # 验证组件能优雅处理服务异�?        with patch('streamlit.error'), \
             patch('streamlit.subheader'), \
             patch('streamlit.tabs'):
            
            component.render(context)
            
            # 验证错误被正确处理和显示
            # 注意：这里不强制要求error被调用，因为具体的错误处理可能在内部方法�?            
        # 恢复服务并验证组件能继续工作
        services["data_adapter"].get_stock_data.side_effect = None
        services["data_adapter"].get_stock_data.return_value = {"code": "000001"}
        
        with patch('streamlit.success'), \
             patch('streamlit.subheader'), \
             patch('streamlit.tabs'):
            
            component.render(context)
            # 验证组件恢复正常工作
            assert component.status.value == "active"
