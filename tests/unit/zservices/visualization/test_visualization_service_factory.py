"""
Visualization service factory unit tests
Test visualization service factory creation, configuration management and singleton behavior
"""

import unittest
from unittest.mock import Mock, patch

from tests.base.base_test_case import BaseTestCase
from zinfra.base.factory_base import SingletonFactory
from zservices.visualization.visualization_service import (
    VisualizationService,
    get_visualization_service,
)
from zservices.visualization.visualization_service_factory import (
    VisualizationServiceFactory,
    get_visualization_service_factory,
    reset_visualization_service_factory_for_tests,
)


class TestVisualizationServiceFactory(BaseTestCase):
    """Visualization service factory unit tests"""

    def setup_method(self, method=None) -> None:
        """Test setup"""
        super().setup_method(method)

        reset_visualization_service_factory_for_tests()

        # Create test configuration
        self.test_config = {
            "visualization_service": {
                "theme": {"primary_color": "#1f77b4", "background_color": "#ffffff"},
                "charts": {"default_width": 800, "default_height": 600},
                "cache": {"enabled": True, "ttl": 300},
            }
        }

        # Create mock config manager
        self.mock_config_manager = Mock()
        self.mock_config_manager.get_config.return_value = self.test_config["visualization_service"]

    def test_factory_inheritance(self):
        """Test factory inherits from SingletonFactory"""
        factory = VisualizationServiceFactory()
        self.assertIsInstance(factory, SingletonFactory)

    def test_direct_factory_construction_is_independent(self):
        """Direct factory construction no longer hides a process singleton."""
        factory1 = VisualizationServiceFactory()
        factory2 = VisualizationServiceFactory()
        self.assertIsNot(factory1, factory2)

    def test_public_factory_getter_keeps_shared_default(self):
        """Public getter remains the shared default factory entry."""
        factory1 = get_visualization_service_factory()
        factory2 = get_visualization_service_factory()
        self.assertIs(factory1, factory2)

    @patch("zservices.visualization.visualization_service_factory.get_config_manager")
    def test_create_service_with_config(self, mock_get_config_manager):
        """Test service creation with configuration"""
        mock_get_config_manager.return_value = self.mock_config_manager

        factory = VisualizationServiceFactory()
        service = factory.create_service()

        self.assertIsInstance(service, VisualizationService)
        mock_get_config_manager.assert_called_once()
        self.mock_config_manager.get_config.assert_called_once_with("visualization_service")

    @patch("zservices.visualization.visualization_service_factory.get_config_manager")
    def test_create_service_without_config(self, mock_get_config_manager):
        """Test service creation without configuration"""
        mock_get_config_manager.return_value = None

        factory = VisualizationServiceFactory()
        service = factory.create_service()

        self.assertIsInstance(service, VisualizationService)

    @patch("zservices.visualization.visualization_service_factory.get_config_manager")
    def test_create_service_with_empty_config(self, mock_get_config_manager):
        """Test service creation with empty configuration"""
        self.mock_config_manager.get_config.return_value = {}
        mock_get_config_manager.return_value = self.mock_config_manager

        factory = VisualizationServiceFactory()
        service = factory.create_service()

        self.assertIsInstance(service, VisualizationService)

    @patch("zservices.visualization.visualization_service_factory.get_config_manager")
    def test_create_service_with_invalid_config(self, mock_get_config_manager):
        """Test service creation with invalid configuration"""
        self.mock_config_manager.get_config.return_value = "invalid_config"
        mock_get_config_manager.return_value = self.mock_config_manager

        factory = VisualizationServiceFactory()
        service = factory.create_service()

        self.assertIsInstance(service, VisualizationService)

    @patch("zservices.visualization.visualization_service_factory.get_config_manager")
    def test_create_service_config_exception(self, mock_get_config_manager):
        """Test service creation when config manager raises exception"""
        mock_get_config_manager.side_effect = RuntimeError("Config error")

        factory = VisualizationServiceFactory()
        service = factory.create_service()

        self.assertIsInstance(service, VisualizationService)

    @patch("zservices.visualization.visualization_service_factory.get_config_manager")
    def test_service_caching(self, mock_get_config_manager):
        """Test service instance caching"""
        mock_get_config_manager.return_value = self.mock_config_manager

        factory = VisualizationServiceFactory()
        service1 = factory.create_service()
        service2 = factory.create_service()

        # Should return the same instance (cached)
        self.assertIs(service1, service2)

    @patch("zservices.visualization.visualization_service_factory.get_config_manager")
    def test_service_recreation_after_reset(self, mock_get_config_manager):
        """Test service recreation after factory reset"""
        mock_get_config_manager.return_value = self.mock_config_manager

        factory = VisualizationServiceFactory()
        service1 = factory.create_service()

        # Reset factory
        factory._service = None
        service2 = factory.create_service()

        # Should create new instance
        self.assertIsNot(service1, service2)
        self.assertIsInstance(service2, VisualizationService)

    def test_get_visualization_service_factory_function(self):
        """Test get_visualization_service_factory function"""
        factory = get_visualization_service_factory()
        self.assertIsInstance(factory, VisualizationServiceFactory)

    @patch("zservices.visualization.visualization_service_factory.get_config_manager")
    def test_get_visualization_service_function(self, mock_get_config_manager):
        """Test get_visualization_service function"""
        mock_get_config_manager.return_value = self.mock_config_manager

        service = get_visualization_service()
        self.assertIsInstance(service, VisualizationService)

    @patch("zservices.visualization.visualization_service_factory.get_config_manager")
    def test_multiple_service_calls_return_same_instance(self, mock_get_config_manager):
        """Test multiple service calls return same instance"""
        mock_get_config_manager.return_value = self.mock_config_manager

        service1 = get_visualization_service()
        service2 = get_visualization_service()
        service3 = get_visualization_service()

        self.assertIs(service1, service2)
        self.assertIs(service2, service3)

    @patch("zservices.visualization.visualization_service_factory.get_config_manager")
    def test_factory_config_handling(self, mock_get_config_manager):
        """Test factory configuration handling"""
        # Test with different config scenarios
        configs = [
            {"theme": {"primary_color": "#ff0000"}},
            {"charts": {"default_width": 1200}},
            {"cache": {"enabled": False}},
            {},
        ]

        for config in configs:
            self.mock_config_manager.get_config.return_value = config
            mock_get_config_manager.return_value = self.mock_config_manager

            factory = VisualizationServiceFactory()
            service = factory.create_service()

            self.assertIsInstance(service, VisualizationService)

    @patch("zservices.visualization.visualization_service_factory.get_config_manager")
    def test_service_initialization_with_theme_config(self, mock_get_config_manager):
        """Test service initialization with theme configuration"""
        theme_config = {
            "theme": {
                "primary_color": "#ff5722",
                "secondary_color": "#ffc107",
                "background_color": "#f5f5f5",
            }
        }
        self.mock_config_manager.get_config.return_value = theme_config
        mock_get_config_manager.return_value = self.mock_config_manager

        factory = VisualizationServiceFactory()
        service = factory.create_service()

        self.assertIsInstance(service, VisualizationService)

    @patch("zservices.visualization.visualization_service_factory.get_config_manager")
    def test_service_initialization_with_charts_config(self, mock_get_config_manager):
        """Test service initialization with charts configuration"""
        charts_config = {
            "charts": {"default_width": 1000, "default_height": 800, "dpi": 100, "format": "png"}
        }
        self.mock_config_manager.get_config.return_value = charts_config
        mock_get_config_manager.return_value = self.mock_config_manager

        factory = VisualizationServiceFactory()
        service = factory.create_service()

        self.assertIsInstance(service, VisualizationService)

    @patch("zservices.visualization.visualization_service_factory.get_config_manager")
    def test_service_initialization_with_cache_config(self, mock_get_config_manager):
        """Test service initialization with cache configuration"""
        cache_config = {"cache": {"enabled": True, "ttl": 600, "max_size": 1000}}
        self.mock_config_manager.get_config.return_value = cache_config
        mock_get_config_manager.return_value = self.mock_config_manager

        factory = VisualizationServiceFactory()
        service = factory.create_service()

        self.assertIsInstance(service, VisualizationService)

    def test_factory_thread_safety(self):
        """Test factory thread safety"""
        import threading

        services = []

        def create_service():
            service = get_visualization_service()
            services.append(service)

        # Create multiple threads
        threads = []
        for _ in range(10):
            thread = threading.Thread(target=create_service)
            threads.append(thread)

        # Start all threads
        for thread in threads:
            thread.start()

        # Wait for all threads to complete
        for thread in threads:
            thread.join()

        # Verify all services are the same instance (singleton behavior)
        for service in services[1:]:
            self.assertIs(services[0], service)

    def test_factory_configuration_persistence(self):
        """Test factory configuration persistence"""
        factory = get_visualization_service_factory()

        # Set configuration
        test_config = {"visualization_service": {"theme": {"primary_color": "#00ff00"}}}
        factory._config = test_config

        # Get new factory instance (should be the same)
        factory2 = get_visualization_service_factory()

        # Verify configuration persistence
        self.assertIs(factory, factory2)
        self.assertEqual(factory2._config, test_config)

    @patch("zservices.visualization.visualization_service.VisualizationService")
    def test_create_instance_logs_failure(self, mock_service_cls):
        """Test service creation failure logging"""
        factory = VisualizationServiceFactory()
        mock_service_cls.side_effect = RuntimeError("service boom")

        with patch.object(factory._logger, "error") as mock_error:
            with self.assertRaises(RuntimeError) as context:
                factory._create_instance()

        self.assertIn("service boom", str(context.exception))
        mock_error.assert_called_once()
        args = mock_error.call_args[0]
        self.assertEqual(args[0], "创建可视化服务实例失败: %s")
        self.assertEqual(str(args[1]), "service boom")

    def test_validate_config_logs_missing_required_key(self):
        """Test validate_config logs missing required key"""
        factory = VisualizationServiceFactory()

        with patch.object(factory, "_merge_config", return_value={}):
            with patch.object(factory._logger, "warning") as mock_warning:
                is_valid = factory.validate_config({})

        self.assertFalse(is_valid)
        mock_warning.assert_called_once_with("配置验证失败: 缺少必需的配置项 %s", "chart_types")

    def test_validate_config_logs_validation_failure(self):
        """Test validate_config logs exception path"""
        factory = VisualizationServiceFactory()

        with patch.object(factory, "_merge_config", side_effect=RuntimeError("merge boom")):
            with patch.object(factory._logger, "error") as mock_error:
                is_valid = factory.validate_config({})

        self.assertFalse(is_valid)
        mock_error.assert_called_once()
        args = mock_error.call_args[0]
        self.assertEqual(args[0], "配置验证失败: %s")
        self.assertEqual(str(args[1]), "merge boom")

    def test_cleanup_logs_failure(self):
        """Test cleanup logs shutdown failure"""
        factory = VisualizationServiceFactory()
        broken_service = Mock()
        broken_service.shutdown.side_effect = RuntimeError("shutdown boom")
        factory._instances["broken"] = broken_service

        with patch.object(factory._logger, "error") as mock_error:
            factory.cleanup()

        mock_error.assert_called_once()
        args = mock_error.call_args[0]
        self.assertEqual(args[0], "可视化服务工厂清理失败: %s")
        self.assertEqual(str(args[1]), "shutdown boom")


if __name__ == "__main__":
    unittest.main(verbosity=2)
