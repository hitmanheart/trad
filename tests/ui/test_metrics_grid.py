#!/usr/bin/env python3
"""
Test metrics grid component

Tests for the MetricsGrid component functionality
"""

from unittest.mock import Mock, patch

import pytest

# Import the component directly without base dependencies
from zui.components.metrics_grid import MetricsGrid
from zui.config.metrics_config import MetricsConfigManager


class TestMetricsGrid:
    """Test MetricsGrid component functionality"""

    @patch('streamlit.columns')
    @patch('streamlit.metric')
    def test_basic_rendering(self, mock_metric, mock_columns):
        """Test basic metrics grid rendering"""
        # Setup
        mock_columns.return_value = [Mock(), Mock(), Mock()]

        metrics_data = {
            'cpu_usage': 75.5,
            'memory_usage': 60.2,
            'disk_usage': 45.8
        }

        # Execute
        grid = MetricsGrid()
        grid.render_basic(metrics_data, num_columns=3)

        # Verify
        mock_columns.assert_called_once_with(3)
        assert mock_metric.call_count == 3

    @patch('streamlit.columns')
    @patch('streamlit.metric')
    def test_config_driven_rendering(self, mock_metric, mock_columns):
        """Test config-driven metrics rendering"""
        # Setup
        mock_columns.return_value = [Mock(), Mock()]

        metrics_data = {
            'cpu_usage': 75.5,
            'memory_usage': 60.2
        }

        config_manager = MetricsConfigManager()

        # Execute
        grid = MetricsGrid()
        grid.render_with_config(metrics_data, config_manager, 'system_overview')

        # Verify
        mock_columns.assert_called_once()
        assert mock_metric.call_count >= 2

    @patch('streamlit.columns')
    @patch('streamlit.metric')
    def test_render_metrics_grid_with_title(self, mock_metric, mock_columns):
        """Test metrics grid rendering with title"""
        mock_columns.return_value = [Mock()]

        metrics_data = [
            {
                "label": "Test Metric",
                "value": "100",
                "delta": "+10"
            }
        ]

        with patch('streamlit.subheader') as mock_subheader:
            self.ui_component._render_metrics_grid(
                title="Test Title",
                metrics_data=metrics_data,
                num_columns=1
            )

            mock_subheader.assert_called_once_with("Test Title")

    @patch('streamlit.columns')
    @patch('streamlit.metric')
    def test_render_metrics_grid_without_title(self, mock_metric, mock_columns):
        """Test metrics grid rendering without title"""
        mock_columns.return_value = [Mock()]

        metrics_data = [
            {
                "label": "Test Metric",
                "value": "100"
            }
        ]

        with patch('streamlit.subheader') as mock_subheader:
            self.ui_component._render_metrics_grid(
                title=None,
                metrics_data=metrics_data,
                num_columns=1
            )

            mock_subheader.assert_not_called()

    @patch('streamlit.columns')
    @patch('streamlit.metric')
    def test_render_metrics_grid_empty_data(self, mock_metric, mock_columns):
        """Test metrics grid rendering with empty data"""
        mock_columns.return_value = []

        # Should not raise exception with empty data
        self.ui_component._render_metrics_grid(
            title="Test Title",
            metrics_data=[],
            num_columns=4
        )

        # Should not create columns for empty data
        mock_columns.assert_not_called()

    @patch('streamlit.columns')
    @patch('streamlit.metric')
    def test_render_metrics_grid_column_distribution(self, mock_metric, mock_columns):
        """Test metrics distribution across columns"""
        # Setup 4 mock columns
        mock_cols = [Mock() for _ in range(4)]
        mock_columns.return_value = mock_cols

        # 6 metrics should distribute across 4 columns
        metrics_data = [
            {"label": f"Metric {i}", "value": str(i * 100)}
            for i in range(1, 7)
        ]

        self.ui_component._render_metrics_grid(
            title=None,
            metrics_data=metrics_data,
            num_columns=4
        )

        # Verify columns creation
        mock_columns.assert_called_once_with(4)

        # Verify all metrics are rendered
        assert mock_metric.call_count == 6

    @patch('streamlit.columns')
    @patch('streamlit.metric')
    def test_render_metrics_grid_optional_fields(self, mock_metric, mock_columns):
        """Test metrics grid with optional fields"""
        mock_columns.return_value = [Mock()]

        # Test with minimal required fields
        metrics_data = [
            {
                "label": "Minimal Metric",
                "value": "100"
                # No delta, help, format, thresholds
            }
        ]

        self.ui_component._render_metrics_grid(
            title=None,
            metrics_data=metrics_data,
            num_columns=1
        )

        # Should handle missing optional fields gracefully
        mock_metric.assert_called_once()

    @patch('streamlit.columns')
    @patch('streamlit.metric')
    def test_render_metrics_grid_with_format(self, mock_metric, mock_columns):
        """Test metrics grid with value formatting"""
        mock_columns.return_value = [Mock()]

        metrics_data = [
            {
                "label": "Formatted Metric",
                "value": 0.1234,
                "format": "percentage"
            }
        ]

        self.ui_component._render_metrics_grid(
            title=None,
            metrics_data=metrics_data,
            num_columns=1
        )

        # Verify metric is called (formatting logic would be in actual implementation)
        mock_metric.assert_called_once()

    def test_render_metrics_grid_data_validation(self):
        """Test data validation for metrics grid"""
        # Test with invalid data structure
        with pytest.raises((KeyError, TypeError)):
            self.ui_component._render_metrics_grid(
                title=None,
                metrics_data=[{"invalid": "data"}],  # Missing required 'label' and 'value'
                num_columns=1
            )

    @patch('streamlit.columns')
    @patch('streamlit.metric')
    def test_render_metrics_grid_column_context(self, mock_metric, mock_columns):
        """Test that metrics are rendered within column context"""
        mock_col = Mock()
        mock_columns.return_value = [mock_col]

        metrics_data = [
            {
                "label": "Context Test",
                "value": "100"
            }
        ]

        self.ui_component._render_metrics_grid(
            title=None,
            metrics_data=metrics_data,
            num_columns=1
        )

        # Verify column context is used
        mock_col.__enter__.assert_called()
        mock_col.__exit__.assert_called()
