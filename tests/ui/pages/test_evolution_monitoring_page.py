#!/usr/bin/env python3
"""
Test evolution monitoring page metrics rendering

Tests for the refactored metrics rendering in EvolutionMonitoringPage
"""

from unittest.mock import patch

from zui.pages.evolution_monitoring_page import EvolutionMonitoringPage


class TestEvolutionMonitoringPageMetrics:
    """Test cases for evolution monitoring page metrics rendering"""

    def setup_method(self):
        """Setup test environment"""
        # Avoid importing/initializing the full Streamlit runtime in unit tests.
        # These tests validate metrics structure and delegation, not Streamlit behavior.
        self._streamlit_patches = [
            patch("zui.pages.evolution_monitoring_page.st.subheader"),
            patch("zui.pages.evolution_monitoring_page.st.warning"),
        ]
        for patcher in self._streamlit_patches:
            patcher.start()

        self.page = EvolutionMonitoringPage()

    def teardown_method(self):
        """Teardown test environment"""
        for patcher in reversed(getattr(self, "_streamlit_patches", [])):
            patcher.stop()

    @patch('zui.pages.evolution_monitoring_page.EvolutionMonitoringPage._render_metrics_grid')
    def test_render_overview_dashboard_metrics(self, mock_render_grid):
        """Test overview dashboard metrics rendering uses data-driven approach"""
        # Mock evolution data
        mock_evolution_data = {
            'current_generation': 15,
            'best_fitness': 0.85,
            'active_tribes': 3,
            'convergence_status': 'converging'
        }

        with patch.object(self.page, '_get_evolution_data', return_value=mock_evolution_data):
            # Call the method that should use _render_metrics_grid
            self.page._render_overview_dashboard()

            # Verify _render_metrics_grid was called
            mock_render_grid.assert_called()

            # Verify the call arguments structure
            call_args = mock_render_grid.call_args
            assert call_args is not None

            # Check that metrics_data is properly structured
            metrics_data = call_args.kwargs.get('metrics_data', [])
            assert len(metrics_data) == 4  # Should have 4 overview metrics

            # Verify required fields in metrics data
            for metric in metrics_data:
                assert 'label' in metric
                assert 'value' in metric
                assert 'help' in metric

    @patch('zui.pages.evolution_monitoring_page.EvolutionMonitoringPage._render_metrics_grid')
    def test_render_mock_overview_metrics(self, mock_render_grid):
        """Test mock overview metrics rendering uses data-driven approach"""
        # Call the mock overview render method
        self.page._render_mock_overview()

        # Verify _render_metrics_grid was called
        mock_render_grid.assert_called()

        # Verify the call arguments structure
        call_args = mock_render_grid.call_args
        assert call_args is not None

        # Check that metrics_data is properly structured
        metrics_data = call_args.kwargs.get('metrics_data', [])
        assert len(metrics_data) == 4  # Should have 4 mock overview metrics

        # Verify specific evolution metrics
        metric_labels = [metric['label'] for metric in metrics_data]
        expected_labels = ['当前代数', '最佳适应度', '活跃部落', '收敛状态']
        for expected_label in expected_labels:
            assert expected_label in metric_labels

    @patch('zui.pages.evolution_monitoring_page.EvolutionMonitoringPage._render_metrics_grid')
    def test_evolution_metrics_data_structure(self, mock_render_grid):
        """Test that evolution metrics data follows expected structure"""
        self.page._render_mock_overview()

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

    @patch('zui.pages.evolution_monitoring_page.EvolutionMonitoringPage._render_metrics_grid')
    def test_metrics_grid_configuration(self, mock_render_grid):
        """Test that metrics grid is configured correctly"""
        self.page._render_overview_dashboard()

        call_args = mock_render_grid.call_args

        # Verify configuration parameters
        assert call_args.kwargs.get('title') is None  # No title for overview dashboard
        assert call_args.kwargs.get('num_columns') == 4  # 4 columns layout

        metrics_data = call_args.kwargs.get('metrics_data', [])
        assert len(metrics_data) > 0  # Should have metrics data

    def test_evolution_monitoring_page_inheritance(self):
        """Test that EvolutionMonitoringPage properly inherits from base class"""
        # Verify the page has access to _render_metrics_grid method
        assert hasattr(self.page, '_render_metrics_grid')
        assert callable(self.page._render_metrics_grid)

    @patch('zui.pages.evolution_monitoring_page.EvolutionMonitoringPage._render_metrics_grid')
    def test_no_manual_columns_usage(self, mock_render_grid):
        """Test that manual st.columns usage has been replaced"""
        # This test ensures the refactoring removed manual column management
        with patch('streamlit.columns') as mock_columns:
            self.page._render_mock_overview()

            # Manual st.columns should not be called in the refactored method
            # (it should only be called within _render_metrics_grid)
            mock_columns.assert_not_called()

            # But _render_metrics_grid should be called
            mock_render_grid.assert_called()

    @patch('zui.pages.evolution_monitoring_page.EvolutionMonitoringPage._render_metrics_grid')
    def test_mock_data_generation(self, mock_render_grid):
        """Test that mock data is properly generated for demonstration"""
        self.page._render_mock_overview()

        call_args = mock_render_grid.call_args
        metrics_data = call_args.kwargs.get('metrics_data', [])

        # Verify mock data has reasonable values
        for metric in metrics_data:
            value = metric.get('value')
            if metric['label'] == '当前代数':
                assert isinstance(value, int) and value > 0
            elif metric['label'] == '最佳适应度':
                assert isinstance(value, (int, float)) and 0 <= value <= 1
            elif metric['label'] == '活跃部落':
                assert isinstance(value, int) and value >= 0
            elif metric['label'] == '收敛状态':
                assert isinstance(value, str) and len(value) > 0

    @patch('zui.pages.evolution_monitoring_page.EvolutionMonitoringPage._render_metrics_grid')
    def test_metrics_help_text_quality(self, mock_render_grid):
        """Test that help text provides meaningful evolution information"""
        self.page._render_overview_dashboard()

        call_args = mock_render_grid.call_args
        metrics_data = call_args.kwargs.get('metrics_data', [])

        for metric in metrics_data:
            help_text = metric.get('help', '')
            # Help text should be non-empty and evolution-related
            assert len(help_text) > 10  # Reasonable minimum length
            assert any(keyword in help_text for keyword in
                      ['进化', '代数', '适应度', '部落', '收敛', '算法', '优化'])

    @patch('zui.pages.evolution_monitoring_page.EvolutionMonitoringPage._render_metrics_grid')
    def test_delta_indicators_presence(self, mock_render_grid):
        """Test that delta indicators are properly configured"""
        self.page._render_mock_overview()

        call_args = mock_render_grid.call_args
        metrics_data = call_args.kwargs.get('metrics_data', [])

        # Verify delta field exists and has appropriate values
        for metric in metrics_data:
            assert 'delta' in metric
            delta = metric.get('delta')
            # Delta can be None, string, or number for trend indication
            assert delta is None or isinstance(delta, (str, int, float))

    @patch('zui.pages.evolution_monitoring_page.EvolutionMonitoringPage._render_metrics_grid')
    def test_multiple_overview_methods_consistency(self, mock_render_grid):
        """Test that both overview methods use consistent structure"""
        # Test overview dashboard
        self.page._render_overview_dashboard()
        overview_call = mock_render_grid.call_args

        # Reset mock
        mock_render_grid.reset_mock()

        # Test mock overview
        self.page._render_mock_overview()
        mock_call = mock_render_grid.call_args

        # Both should have same structure
        overview_metrics = overview_call.kwargs.get('metrics_data', [])
        mock_metrics = mock_call.kwargs.get('metrics_data', [])

        assert len(overview_metrics) == len(mock_metrics)  # Same number of metrics

        # Same metric labels
        overview_labels = [m['label'] for m in overview_metrics]
        mock_labels = [m['label'] for m in mock_metrics]
        assert overview_labels == mock_labels
