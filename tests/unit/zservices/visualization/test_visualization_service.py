#!/usr/bin/env python3
"""Visualization service tests."""

import os
import tempfile
import unittest
from unittest.mock import Mock, patch

from zinfra.base.service_governance_base import ServiceGovernanceBase

from zservices.visualization.visualization_service import VisualizationService


class TestVisualizationService(unittest.TestCase):
    """Test visualization service functionality."""

    def setUp(self):
        """Set up test environment."""
        # Create test configuration
        self.test_config = {
            "theme": {
                "primary_color": "#1f77b4",
                "background_color": "#ffffff",
                "font_family": "Arial"
            },
            "charts": {
                "default_width": 800,
                "default_height": 600,
                "enable_interactivity": True
            },
            "cache": {
                "enabled": True,
                "ttl": 300,
                "max_size": 100
            },
            "export": {
                "default_format": "png",
                "quality": 95,
                "dpi": 300
            }
        }

        # Create mock configuration manager
        self.mock_config_manager = Mock()
        self.mock_config_manager.get_config.return_value = self.test_config

    def test_service_initialization(self):
        """Test service initialization."""
        # Test default initialization
        service = VisualizationService()

        # Verify inheritance
        self.assertIsInstance(service, ServiceGovernanceBase)

        # Verify basic attributes
        self.assertEqual(service.service_name, "visualization_service")
        self.assertIsNotNone(service.logger)
        self.assertTrue(service.is_initialized)

    def test_service_initialization_with_config(self):
        """Test service initialization with configuration."""
        service = VisualizationService(
            config_manager=self.mock_config_manager
        )

        # Verify configuration loading
        self.mock_config_manager.get_config.assert_called()
        self.assertTrue(service.is_initialized)

    def test_load_config(self):
        """Test configuration loading."""
        service = VisualizationService()

        # Test configuration loading
        config = service._load_config()

        # Verify default configuration structure
        self.assertIn("theme", config)
        self.assertIn("charts", config)
        self.assertIn("cache", config)
        self.assertIn("export", config)

        # Verify default values
        self.assertEqual(config["theme"]["primary_color"], "#1f77b4")
        self.assertEqual(config["charts"]["default_width"], 800)
        self.assertTrue(config["cache"]["enabled"])

    @patch('zui.components.evolution_visualization.EvolutionVisualization')
    def test_initialize_components(self, mock_evolution_viz):
        """Test component initialization."""
        # Setup mock
        mock_evolution_viz.return_value = Mock()

        service = VisualizationService()
        service._initialize_components()

        # Verify component initialization
        self.assertIsNotNone(service._evolution_visualization)

    def test_apply_theme(self):
        """Test theme application."""
        service = VisualizationService()

        theme_config = {
            "primary_color": "#ff0000",
            "background_color": "#000000",
            "font_family": "Helvetica"
        }

        # Apply theme
        service._apply_theme(theme_config)

        # Verify theme settings
        self.assertEqual(service._current_theme["primary_color"], "#ff0000")
        self.assertEqual(service._current_theme["background_color"], "#000000")

    @patch('zui.components.evolution_visualization.EvolutionVisualization')
    def test_render_evolution_chart_success(self, mock_evolution_viz):
        """Test evolution chart rendering success."""
        # Setup mock
        mock_component = Mock()
        mock_component.render_evolution_timeline.return_value = "chart_result"
        mock_evolution_viz.return_value = mock_component

        service = VisualizationService()
        service._initialize_components()

        # Test data
        test_data = {
            "generations": [1, 2, 3],
            "fitness": [0.5, 0.7, 0.9]
        }

        # Render chart
        result = service.render_evolution_chart(
            data=test_data,
            chart_type="timeline"
        )

        # Verify result
        self.assertEqual(result, "chart_result")
        mock_component.render_evolution_timeline.assert_called_once()

    @patch('zui.components.evolution_visualization.EvolutionVisualization')
    def test_render_evolution_chart_failure(self, mock_evolution_viz):
        """Test evolution chart rendering failure."""
        # Setup mock to raise exception
        mock_component = Mock()
        mock_component.render_evolution_timeline.side_effect = Exception("Rendering failed")
        mock_evolution_viz.return_value = mock_component

        service = VisualizationService()
        service._initialize_components()

        test_data = {"generations": [1, 2, 3]}

        # Render chart should return None
        result = service.render_evolution_chart(
            data=test_data,
            chart_type="timeline"
        )

        self.assertIsNone(result)

    def test_render_system_dashboard(self):
        """Test system dashboard rendering."""
        service = VisualizationService()

        # Test metrics data
        metrics = {
            "cpu_usage": 75.5,
            "memory_usage": 60.2,
            "disk_usage": 45.8,
            "network_io": 1024
        }

        # Since there's no actual dashboard component, test basic logic
        result = service.render_system_dashboard(metrics=metrics)

        # Verify return result (current implementation returns None)
        self.assertIsNone(result)

    def test_export_chart_success(self):
        """Test chart export success."""
        service = VisualizationService()

        # Create temporary file
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as temp_file:
            temp_path = temp_file.name

        try:
            # Mock chart data
            chart_data = Mock()
            chart_data.write_image = Mock()

            # Export chart
            result = service.export_chart(
                chart_data=chart_data,
                export_format="png",
                output_path=temp_path
            )

            # Verify export call
            chart_data.write_image.assert_called_once_with(temp_path)
            self.assertTrue(result)

        finally:
            # Clean up temporary file
            if os.path.exists(temp_path):
                os.unlink(temp_path)

    def test_export_chart_failure(self):
        """Test chart export failure."""
        service = VisualizationService()

        # Mock chart data raising exception
        chart_data = Mock()
        chart_data.write_image.side_effect = Exception("Export failed")

        # Export chart should return False
        result = service.export_chart(
            chart_data=chart_data,
            export_format="png",
            output_path="/invalid/path"
        )

        self.assertFalse(result)

    def test_get_service_status(self):
        """Test service status retrieval."""
        service = VisualizationService()

        # Get service status
        status = service.get_service_status()

        # Verify status structure
        self.assertIsInstance(status, dict)
        self.assertIn("service_name", status)
        self.assertIn("is_initialized", status)
        self.assertIn("component_count", status)
        self.assertIn("cache_enabled", status)

        # Verify status values
        self.assertEqual(status["service_name"], "visualization_service")
        self.assertTrue(status["is_initialized"])

    def test_cleanup_resources(self):
        """Test resource cleanup."""
        service = VisualizationService()

        # Cleanup resources
        result = service.cleanup_resources()

        # Verify cleanup result
        self.assertTrue(result)

    def test_validate_chart_data(self):
        """Test chart data validation."""
        service = VisualizationService()

        # Test valid data
        valid_data = {
            "x": [1, 2, 3],
            "y": [4, 5, 6],
            "labels": ["A", "B", "C"]
        }
        is_valid, errors = service._validate_chart_data(valid_data)
        self.assertTrue(is_valid)
        self.assertEqual(len(errors), 0)

        # Test invalid data
        invalid_data = {
            "x": [1, 2, 3],
            "y": [4, 5],  # Length mismatch
            "labels": ["A", "B", "C"]
        }
        is_valid, errors = service._validate_chart_data(invalid_data)
        self.assertFalse(is_valid)
        self.assertGreater(len(errors), 0)

    def test_generate_chart_id(self):
        """Test chart ID generation."""
        service = VisualizationService()

        # Generate chart ID
        chart_id = service._generate_chart_id("test_chart")

        # Verify ID format
        self.assertIsInstance(chart_id, str)
        self.assertTrue(chart_id.startswith("test_chart_"))
        self.assertGreater(len(chart_id), len("test_chart_"))

    def test_cache_operations(self):
        """Test cache operations."""
        service = VisualizationService()

        # Test cache storage
        cache_key = "test_key"
        cache_value = {"data": [1, 2, 3]}

        # Store in cache
        result = service._cache_set(cache_key, cache_value)
        self.assertTrue(result)

        # Retrieve from cache
        retrieved_value = service._cache_get(cache_key)
        self.assertEqual(retrieved_value, cache_value)

        # Test cache miss
        missing_value = service._cache_get("nonexistent_key")
        self.assertIsNone(missing_value)

    def test_theme_validation(self):
        """Test theme validation."""
        service = VisualizationService()

        # Test valid theme
        valid_theme = {
            "primary_color": "#1f77b4",
            "background_color": "#ffffff",
            "font_family": "Arial"
        }
        is_valid, errors = service._validate_theme(valid_theme)
        self.assertTrue(is_valid)
        self.assertEqual(len(errors), 0)

        # Test invalid theme
        invalid_theme = {
            "primary_color": "invalid_color",  # Invalid color format
            "background_color": "#ffffff",
            "font_family": ""  # Empty font family
        }
        is_valid, errors = service._validate_theme(invalid_theme)
        self.assertFalse(is_valid)
        self.assertGreater(len(errors), 0)

    def test_chart_configuration(self):
        """Test chart configuration."""
        service = VisualizationService()

        # Test chart configuration
        chart_config = {
            "type": "line",
            "title": "Test Chart",
            "width": 800,
            "height": 600,
            "interactive": True
        }

        # Apply chart configuration
        result = service._configure_chart(chart_config)

        # Verify configuration result
        self.assertIsInstance(result, dict)
        self.assertIn("type", result)
        self.assertIn("title", result)
        self.assertEqual(result["width"], 800)
        self.assertEqual(result["height"], 600)

    def test_error_handling(self):
        """Test error handling."""
        service = VisualizationService()

        # Test error handling with invalid parameters
        with self.assertRaises(ValueError):
            service.render_evolution_chart(data=None, chart_type="invalid_type")

        # Test error handling with empty data
        result = service.render_evolution_chart(data={}, chart_type="timeline")
        self.assertIsNone(result)

    def test_performance_metrics(self):
        """Test performance metrics."""
        service = VisualizationService()

        # Get performance metrics
        metrics = service.get_performance_metrics()

        # Verify metrics structure
        self.assertIsInstance(metrics, dict)
        self.assertIn("render_count", metrics)
        self.assertIn("export_count", metrics)
        self.assertIn("cache_hits", metrics)
        self.assertIn("cache_misses", metrics)

        # Verify metrics are non-negative
        self.assertGreaterEqual(metrics["render_count"], 0)
        self.assertGreaterEqual(metrics["export_count"], 0)
        self.assertGreaterEqual(metrics["cache_hits"], 0)
        self.assertGreaterEqual(metrics["cache_misses"], 0)


if __name__ == "__main__":
    unittest.main()
