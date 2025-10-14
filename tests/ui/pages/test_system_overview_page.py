#!/usr/bin/env python3
"""
Test system overview page metrics rendering

Tests for the refactored metrics rendering in SystemOverviewPage
"""

from unittest.mock import patch

from zui.pages.system_overview_page import SystemOverviewPage


class TestSystemOverviewPageMetrics:
    """Test cases for system overview page metrics rendering"""

    def setup_method(self):
        """Setup test environment"""
        self.page = SystemOverviewPage()

    @patch('zui.pages.system_overview_page.SystemOverviewPage._render_metrics_grid')
    def test_render_system_status_metrics(self, mock_render_grid):
        """Test system status metrics rendering uses data-driven approach"""
        # Mock the system status data
        with patch.object(self.page, '_get_system_status', return_value={
            'status': 'healthy',
            'uptime': '2 days, 3 hours',
            'modules': {'active': 8, 'total': 10},
            'connections': 15
        }):
            # Call the method that should use _render_metrics_grid
            self.page._render_system_status()

            # Verify _render_metrics_grid was called
            mock_render_grid.assert_called()

            # Verify the call arguments structure
            call_args = mock_render_grid.call_args
            assert call_args is not None

            # Check that metrics_data is properly structured
            metrics_data = call_args.kwargs.get('metrics_data', [])
            assert len(metrics_data) == 4  # Should have 4 system status metrics

            # Verify required fields in metrics data
            for metric in metrics_data:
                assert 'label' in metric
                assert 'value' in metric
                assert 'help' in metric

    @patch('zui.pages.system_overview_page.SystemOverviewPage._render_metrics_grid')
    def test_render_resource_monitoring_metrics(self, mock_render_grid):
        """Test resource monitoring metrics rendering uses data-driven approach"""
        # Call the resource monitoring render method
        self.page._render_resource_monitoring()

        # Verify _render_metrics_grid was called
        mock_render_grid.assert_called()

        # Verify the call arguments structure
        call_args = mock_render_grid.call_args
        assert call_args is not None

        # Check that metrics_data is properly structured
        metrics_data = call_args.kwargs.get('metrics_data', [])
        assert len(metrics_data) == 4  # Should have 4 resource metrics

        # Verify specific resource metrics
        metric_labels = [metric['label'] for metric in metrics_data]
        expected_labels = ['CPU使用率', '内存使用率', '磁盘使用率', '网络流量']
        for expected_label in expected_labels:
            assert expected_label in metric_labels

    @patch('zui.pages.system_overview_page.SystemOverviewPage._render_metrics_grid')
    def test_metrics_data_structure_validation(self, mock_render_grid):
        """Test that metrics data follows the expected structure"""
        self.page._render_resource_monitoring()

        call_args = mock_render_grid.call_args
        metrics_data = call_args.kwargs.get('metrics_data', [])

        # Validate each metric has required fields
        for metric in metrics_data:
            assert isinstance(metric, dict)
            assert 'label' in metric
            assert 'value' in metric
            assert 'delta' in metric
            assert 'help' in metric

            # Validate field types
            assert isinstance(metric['label'], str)
            assert isinstance(metric['help'], str)

    @patch('zui.pages.system_overview_page.SystemOverviewPage._render_metrics_grid')
    def test_metrics_grid_configuration(self, mock_render_grid):
        """Test that metrics grid is configured correctly"""
        self.page._render_resource_monitoring()

        call_args = mock_render_grid.call_args

        # Verify configuration parameters
        assert call_args.kwargs.get('title') is None  # No title for resource monitoring
        assert call_args.kwargs.get('num_columns') == 4  # 4 columns layout

        metrics_data = call_args.kwargs.get('metrics_data', [])
        assert len(metrics_data) > 0  # Should have metrics data

    def test_system_overview_page_inheritance(self):
        """Test that SystemOverviewPage properly inherits from base class"""
        # Verify the page has access to _render_metrics_grid method
        assert hasattr(self.page, '_render_metrics_grid')
        assert callable(self.page._render_metrics_grid)

    @patch('zui.pages.system_overview_page.SystemOverviewPage._render_metrics_grid')
    def test_no_manual_columns_usage(self, mock_render_grid):
        """Test that manual st.columns usage has been replaced"""
        # This test ensures the refactoring removed manual column management
        with patch('streamlit.columns') as mock_columns:
            self.page._render_resource_monitoring()

            # Manual st.columns should not be called in the refactored method
            # (it should only be called within _render_metrics_grid)
            mock_columns.assert_not_called()

            # But _render_metrics_grid should be called
            mock_render_grid.assert_called()

    @patch('zui.pages.system_overview_page.SystemOverviewPage._render_metrics_grid')
    def test_metrics_help_text_quality(self, mock_render_grid):
        """Test that help text provides meaningful information"""
        self.page._render_resource_monitoring()

        call_args = mock_render_grid.call_args
        metrics_data = call_args.kwargs.get('metrics_data', [])

        for metric in metrics_data:
            help_text = metric.get('help', '')
            # Help text should be non-empty and descriptive
            assert len(help_text) > 10  # Reasonable minimum length
            assert '使用率' in help_text or '流量' in help_text or '趋势' in help_text
