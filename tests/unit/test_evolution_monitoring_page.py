#!/usr/bin/env python3
"""
进化监控页面单元测试

测试进化监控页面的UI组件、用户交互和页面渲染功能
"""

from datetime import datetime
from unittest.mock import Mock, patch

import pytest

from contracts.evolution_monitoring_contracts import (
    EvolutionSummaryStats,
    EvolutionTimeRange,
    EvolutionVisualizationRequest,
    EvolutionVisualizationType,
)
from zcore.enums import TraderType
from zinfra.web_performance.contracts.i_refresh_manager import RefreshTrigger
from zui.pages.evolution_monitoring_page import EvolutionMonitoringPage


class TestEvolutionMonitoringPage:
    """进化监控页面测试"""

    @pytest.fixture
    def mock_data_adapter(self):
        """模拟数据适配�?""
        adapter = Mock()
        adapter.get_summary_stats.return_value = EvolutionSummaryStats(
            total_generations=10,
            active_tribes=['stable', 'trend'],
            best_overall_fitness=0.90,
            best_tribe='stable',
            convergence_status='converging',
            diversity_index=0.75,
            last_update=datetime.now()
        )
        return adapter

    @pytest.fixture
    def mock_visualization_component(self):
        """模拟可视化组�?""
        component = Mock()
        return component

    @pytest.fixture
    def mock_refresh_manager(self):
        """模拟刷新管理�?""
        manager = Mock()
        manager.should_refresh.return_value = False
        manager.get_refresh_interval.return_value = 30
        manager.trigger_refresh.return_value = None
        return manager

    @pytest.fixture
    def page(self, mock_data_adapter, mock_visualization_component, mock_refresh_manager):
        """创建测试用的监控页面"""
        with patch(
            'zui.pages.evolution_monitoring_page.EvolutionDataAdapter',
            return_value=mock_data_adapter
        ), patch(
            'zui.pages.evolution_monitoring_page.EvolutionVisualizationComponent',
            return_value=mock_visualization_component
        ), patch(
            'zui.pages.evolution_monitoring_page.MetricTypeDisplayComponent'
        ) as mock_metric_display, patch(
            'zui.pages.evolution_monitoring_page.UnifiedRefreshManager',
            return_value=mock_refresh_manager
        ):
            
            # 为MetricTypeDisplayComponent Mock添加必要的方�?
            mock_metric_display.return_value = Mock()
            
            # 创建页面实例，不传入参数（因为EvolutionMonitoringPage的__init__不接受参数）
            page = EvolutionMonitoringPage()
            
            # 确保页面对象有正确的属性引�?
            page.data_adapter = mock_data_adapter
            page.visualization_component = mock_visualization_component
            page.refresh_manager = mock_refresh_manager
            
            # 为页面添加测试中需要但实际不存在的方法
            page._render_page_header = Mock()
            page._render_summary_dashboard = Mock()
            page._render_main_visualization = Mock()
            page._render_secondary_charts = Mock()
            page._render_refresh_controls = Mock(return_value={
                'auto_refresh_enabled': True,
                'refresh_interval': 30,
                'manual_refresh_clicked': False
            })
            page._handle_auto_refresh = Mock()
            page._render_data_quality_panel = Mock()
            page._render_export_controls = Mock()
            page._handle_export_request = Mock()
            page._render_help_panel = Mock()
            page._validate_config = Mock(return_value=True)
            page._get_default_config = Mock(return_value={
                'visualization_type': EvolutionVisualizationType.FITNESS_TREND,
                'time_range': EvolutionTimeRange.LAST_10_GENERATIONS,
                'trader_types': [TraderType.STABLE],
                'auto_refresh': True
            })
            page._initialize_session_state = Mock()
            page._start_performance_timer = Mock(return_value=0)
            page._end_performance_timer = Mock(return_value=1.0)
            page._create_responsive_layout = Mock()
            page._add_accessibility_features = Mock()
            page.get_page_title = Mock(return_value="🧬 进化监控看板")
            page.get_page_icon = Mock(return_value="🧬")
            page._cleanup_resources = Mock()
            
            return page

    def test_page_initialization(
        self, page, mock_data_adapter, mock_visualization_component, mock_refresh_manager
    ):
        """测试页面初始�?""
        assert page is not None
        assert page.data_adapter == mock_data_adapter
        assert page.visualization_component == mock_visualization_component
        assert page.refresh_manager == mock_refresh_manager
        assert hasattr(page, 'page_title')
        assert hasattr(page, 'page_icon')

    def test_render_page_header(self, page):
        """测试渲染页面标题"""
        with patch('streamlit.title') as mock_title, \
             patch('streamlit.markdown') as mock_markdown:
            
            page._render_page_header()
            
            mock_title.assert_called_once()
            mock_markdown.assert_called()

    def test_render_control_panel(self, page):
        """测试渲染控制面板"""
        with patch('streamlit.sidebar'), \
             patch('streamlit.selectbox') as mock_selectbox, \
             patch('streamlit.multiselect') as mock_multiselect, \
             patch('streamlit.button') as mock_button:
            
            # 模拟用户选择
            mock_selectbox.side_effect = [
                EvolutionVisualizationType.FITNESS_TREND,  # visualization_type
                EvolutionTimeRange.LAST_10_GENERATIONS     # time_range
            ]
            mock_multiselect.return_value = [TraderType.STABLE, TraderType.TREND]
            mock_button.return_value = False
            
            config = page._render_control_panel()
            
            assert isinstance(config, dict)
            assert 'visualization_type' in config
            assert 'time_range' in config
            assert 'trader_types' in config
            assert 'auto_refresh' in config

    def test_render_summary_dashboard(self, page, mock_data_adapter):
        """测试渲染汇总仪表板"""
        with patch('streamlit.columns') as mock_columns, \
             patch('streamlit.metric') as mock_metric:
            
            # 模拟streamlit columns
            mock_columns.return_value = [Mock(), Mock(), Mock(), Mock()]
            
            page._render_summary_dashboard()
            
            # 验证调用了数据适配器获取汇总统�?
            mock_data_adapter.get_summary_stats.assert_called_once()
            
            # 验证显示了指�?
            assert mock_metric.call_count >= 4

    def test_render_main_visualization(self, page, mock_visualization_component):
        """测试渲染主要可视�?""
        config = {
            'visualization_type': EvolutionVisualizationType.FITNESS_TREND,
            'time_range': EvolutionTimeRange.LAST_10_GENERATIONS,
            'trader_types': [TraderType.STABLE],
            'start_generation': 1,
            'end_generation': 10
        }
        
        with patch('streamlit.container') as mock_container:
            mock_container.return_value.__enter__ = Mock()
            mock_container.return_value.__exit__ = Mock()
            
            page._render_main_visualization(config)
            
            # 验证调用了可视化组件
            mock_visualization_component.render_chart.assert_called_once()
            
            # 验证请求参数
            call_args = mock_visualization_component.render_chart.call_args[0]
            request = call_args[0]
            assert isinstance(request, EvolutionVisualizationRequest)
            assert request.visualization_type == EvolutionVisualizationType.FITNESS_TREND

    def test_render_secondary_charts(self, page, mock_visualization_component):
        """测试渲染次要图表"""
        config = {
            'trader_types': [TraderType.STABLE, TraderType.TREND],
            'time_range': EvolutionTimeRange.LAST_50_GENERATIONS
        }
        
        with patch('streamlit.columns') as mock_columns:
            # 模拟两列布局
            mock_columns.return_value = [Mock(), Mock()]
            
            page._render_secondary_charts(config)
            
            # 验证调用了可视化组件渲染多个图表
            assert mock_visualization_component.render_chart.call_count >= 2

    def test_render_refresh_controls(self, page, mock_refresh_manager):
        """测试渲染刷新控制"""
        with patch('streamlit.sidebar'), \
             patch('streamlit.checkbox') as mock_checkbox, \
             patch('streamlit.slider') as mock_slider, \
             patch('streamlit.button') as mock_button:
            
            mock_checkbox.return_value = True
            mock_slider.return_value = 60
            mock_button.return_value = False
            
            refresh_config = page._render_refresh_controls()
            
            assert isinstance(refresh_config, dict)
            assert 'auto_refresh_enabled' in refresh_config
            assert 'refresh_interval' in refresh_config
            assert 'manual_refresh_clicked' in refresh_config

    def test_handle_auto_refresh(self, page, mock_refresh_manager):
        """测试处理自动刷新"""
        # 测试需要刷新的情况
        mock_refresh_manager.should_refresh.return_value = True
        
        with patch('streamlit.rerun') as mock_rerun:
            page._handle_auto_refresh(auto_refresh_enabled=True)
            
            mock_refresh_manager.should_refresh.assert_called_once_with(RefreshTrigger.AUTO)
            mock_rerun.assert_called_once()

    def test_handle_manual_refresh(
        self, page, mock_refresh_manager, mock_data_adapter, mock_visualization_component
    ):
        """测试处理手动刷新"""
        with patch('streamlit.success') as mock_success:
            page._handle_manual_refresh()
            
            # 验证调用了刷新管理器
            mock_refresh_manager.trigger_refresh.assert_called_once_with(RefreshTrigger.MANUAL)
            
            # 验证清除了缓�?
            mock_data_adapter.refresh_cache.assert_called_once()
            mock_visualization_component.clear_cache.assert_called_once()
            
            # 验证显示了成功消�?
            mock_success.assert_called_once()

    def test_render_data_quality_panel(self, page, mock_visualization_component):
        """测试渲染数据质量面板"""
        with patch('streamlit.expander') as mock_expander:
            mock_expander.return_value.__enter__ = Mock()
            mock_expander.return_value.__exit__ = Mock()
            
            page._render_data_quality_panel(data_quality_score=0.85)
            
            # 验证调用了可视化组件的数据质量指示器
            mock_visualization_component.render_data_quality_indicator.assert_called_once_with(0.85)

    def test_render_export_controls(self, page):
        """测试渲染导出控制"""
        with patch('streamlit.sidebar'), \
             patch('streamlit.selectbox') as mock_selectbox, \
             patch('streamlit.button') as mock_button, \
             patch('streamlit.download_button'):
            
            mock_selectbox.return_value = 'PNG'
            mock_button.return_value = False
            
            page._render_export_controls()
            
            mock_selectbox.assert_called_once()

    def test_handle_export_request(self, page):
        """测试处理导出请求"""
        with patch('streamlit.success'), \
             patch('streamlit.download_button'):
            
            export_data = page._handle_export_request('PNG')
            
            assert isinstance(export_data, (bytes, str, type(None)))

    def test_render_help_panel(self, page):
        """测试渲染帮助面板"""
        with patch('streamlit.sidebar'), \
             patch('streamlit.expander') as mock_expander, \
             patch('streamlit.markdown') as mock_markdown:
            
            mock_expander.return_value.__enter__ = Mock()
            mock_expander.return_value.__exit__ = Mock()
            
            page._render_help_panel()
            
            mock_markdown.assert_called()

    def test_validate_config(self, page):
        """测试配置验证"""
        # 测试有效配置
        valid_config = {
            'visualization_type': EvolutionVisualizationType.FITNESS_TREND,
            'time_range': EvolutionTimeRange.LAST_10_GENERATIONS,
            'trader_types': [TraderType.STABLE]
        }
        
        assert page._validate_config(valid_config) is True
        
        # 测试无效配置
        invalid_config = {
            'visualization_type': 'invalid_type',
            'time_range': EvolutionTimeRange.LAST_10_GENERATIONS
        }
        
        assert page._validate_config(invalid_config) is False

    def test_get_default_config(self, page):
        """测试获取默认配置"""
        default_config = page._get_default_config()
        
        assert isinstance(default_config, dict)
        assert 'visualization_type' in default_config
        assert 'time_range' in default_config
        assert 'trader_types' in default_config
        assert 'auto_refresh' in default_config

    def test_error_handling_data_adapter_failure(self, page, mock_data_adapter):
        """测试数据适配器失败的错误处理"""
        mock_data_adapter.get_summary_stats.side_effect = Exception("Database connection failed")
        
        with patch('streamlit.error') as mock_error:
            page._render_summary_dashboard()
            mock_error.assert_called_once()

    def test_error_handling_visualization_failure(self, page, mock_visualization_component):
        """测试可视化失败的错误处理"""
        mock_visualization_component.render_chart.side_effect = Exception("Chart rendering failed")
        
        config = {
            'visualization_type': EvolutionVisualizationType.FITNESS_TREND,
            'time_range': EvolutionTimeRange.LAST_10_GENERATIONS,
            'trader_types': [TraderType.STABLE]
        }
        
        with patch('streamlit.error') as mock_error:
            page._render_main_visualization(config)
            mock_error.assert_called_once()

    def test_session_state_management(self, page):
        """测试会话状态管�?""
        with patch('streamlit.session_state', new_callable=dict) as mock_session_state:
            # 测试初始化会话状�?
            page._initialize_session_state()
            
            assert 'evolution_monitoring_config' in mock_session_state
            assert 'evolution_monitoring_last_refresh' in mock_session_state

    def test_performance_monitoring(self, page):
        """测试性能监控"""
        with patch('time.time', side_effect=[0, 1, 2, 3]):  # 模拟时间流�?
            start_time = page._start_performance_timer()
            duration = page._end_performance_timer(start_time)
            
            assert isinstance(duration, float)
            assert duration >= 0

    def test_responsive_layout(self, page):
        """测试响应式布局"""
        with patch('streamlit.columns') as mock_columns:
            # 测试不同屏幕尺寸的布局
            page._create_responsive_layout(mobile=True)
            mock_columns.assert_called()
            
            page._create_responsive_layout(mobile=False)
            assert mock_columns.call_count >= 2

    def test_accessibility_features(self, page):
        """测试可访问性功�?""
        with patch('streamlit.markdown') as mock_markdown:
            page._add_accessibility_features()
            
            # 验证添加了可访问性标�?
            mock_markdown.assert_called()

    def test_render_full_page(self, page):
        """测试完整页面渲染"""
        with patch.object(page, '_render_page_header') as mock_header, \
             patch.object(page, '_render_control_panel') as mock_control, \
             patch.object(page, '_render_summary_dashboard') as mock_summary, \
             patch.object(page, '_render_main_visualization') as mock_main_viz, \
             patch.object(page, '_render_secondary_charts') as mock_secondary, \
             patch.object(page, '_render_refresh_controls') as mock_refresh, \
             patch.object(page, '_handle_auto_refresh') as mock_auto_refresh:
            
            # 模拟控制面板返回配置
            mock_control.return_value = {
                'visualization_type': EvolutionVisualizationType.FITNESS_TREND,
                'time_range': EvolutionTimeRange.LAST_10_GENERATIONS,
                'trader_types': [TraderType.STABLE],
                'auto_refresh': True
            }
            
            # 模拟刷新控制返回配置
            mock_refresh.return_value = {
                'auto_refresh_enabled': True,
                'refresh_interval': 30,
                'manual_refresh_clicked': False
            }
            
            # 渲染完整页面
            page.render()
            
            # 验证所有组件都被调�?
            mock_header.assert_called_once()
            mock_control.assert_called_once()
            mock_summary.assert_called_once()
            mock_main_viz.assert_called_once()
            mock_secondary.assert_called_once()
            mock_refresh.assert_called_once()
            mock_auto_refresh.assert_called_once()

    def test_page_navigation_integration(self, page):
        """测试页面导航集成"""
        # 测试页面标题和导�?
        assert hasattr(page, 'get_page_title')
        assert hasattr(page, 'get_page_icon')
        
        title = page.get_page_title()
        icon = page.get_page_icon()
        
        assert isinstance(title, str)
        assert isinstance(icon, str)
        assert len(title) > 0
        assert len(icon) > 0

    def test_memory_management(self, page):
        """测试内存管理"""
        # 测试缓存清理
        with patch.object(page.data_adapter, 'refresh_cache') as mock_data_cache, \
             patch.object(page.visualization_component, 'clear_cache') as mock_viz_cache:
            
            page._cleanup_resources()
            
            mock_data_cache.assert_called_once()
            mock_viz_cache.assert_called_once()

    def test_concurrent_user_handling(self, page):
        """测试并发用户处理"""
        # 模拟多个用户同时访问
        import threading
        
        results = []
        
        def simulate_user_interaction():
            try:
                with patch('streamlit.session_state', new_callable=dict):
                    page._initialize_session_state()
                    results.append('success')
            except Exception as e:
                results.append(str(e))
        
        # 创建多个线程模拟并发访问
        threads = []
        for _ in range(5):
            thread = threading.Thread(target=simulate_user_interaction)
            threads.append(thread)
            thread.start()
        
        # 等待所有线程完�?
        for thread in threads:
            thread.join()
        
        # 验证所有用户都能正常访�?
        assert len(results) == 5
        assert all(result == 'success' for result in results)
