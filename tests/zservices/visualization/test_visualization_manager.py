#!/usr/bin/env python3
"""Visualization manager unit tests"""

import unittest

from tests.base.base_test_case import BaseTestCase


class TestVisualizationManager(BaseTestCase):
    """Visualization manager tests"""

    mock_config: dict[str, dict[str, object]]

    def setUp(self) -> None:
        """Test setup"""
        super().setUp()
        self.mock_config = {
            "service_config": {"auto_initialize": True, "retry_attempts": 3, "timeout_seconds": 30},
            "performance_monitoring": {"enabled": True, "metrics_interval": 60},
            "health_check": {"enabled": True, "check_interval": 30},
        }

    def test_manager_initialization(self) -> None:
        """Test manager initialization"""
        try:
            from zservices.visualization.visualization_manager import VisualizationManager

            # Test default initialization
            manager = VisualizationManager()
            self.assertIsNotNone(manager)
            self.assertEqual(manager._manager_name, "visualization_manager")

            # Test initialization with configuration
            manager_with_config = VisualizationManager(config=self.mock_config)
            self.assertIsNotNone(manager_with_config)

        except ImportError as e:
            self.skipTest(f"Cannot import VisualizationManager: {e}")

    def test_manager_service_management(self) -> None:
        """Test manager service management functionality"""
        try:
            from zservices.visualization.visualization_manager import VisualizationManager

            manager = VisualizationManager(config=self.mock_config)

            # Test service initialization method exists
            self.assertTrue(hasattr(manager, "_initialize"))

            # Test configuration retrieval
            if hasattr(manager, "get_config"):
                config = manager.get_config()
                self.assertIsNotNone(config)

        except ImportError as e:
            self.skipTest(f"Cannot import VisualizationManager: {e}")

    def test_manager_health_check(self) -> None:
        """Test manager health check"""
        try:
            from zservices.visualization.visualization_manager import VisualizationManager

            manager = VisualizationManager(config=self.mock_config)

            # Test health check method exists
            if hasattr(manager, "health_check"):
                health_status = manager.health_check()
                self.assertIsInstance(health_status, dict)
                self.assertIn("status", health_status)

        except ImportError as e:
            self.skipTest(f"Cannot import VisualizationManager: {e}")

    def test_manager_error_handling(self) -> None:
        """Test manager error handling"""
        try:
            from zservices.visualization.visualization_manager import VisualizationManager

            # Test invalid configuration handling
            invalid_config = {"invalid": "config"}
            manager = VisualizationManager(config=invalid_config)
            self.assertIsNotNone(manager)

        except ImportError as e:
            self.skipTest(f"Cannot import VisualizationManager: {e}")

        # Expected possible configuration errors, but should not cause complete initialization failure

    def test_merge_config_with_default(self) -> None:
        """部分配置应自动补全默认字段"""
        from zservices.visualization.visualization_manager import VisualizationManager

        partial = {"service_config": {"auto_initialize": False}}
        manager = VisualizationManager(config=partial)
        cfg = manager._config
        assert isinstance(cfg, dict)

        # 未提供的必需块应被填充
        self.assertIn("performance_monitoring", cfg)
        self.assertIn("health_check", cfg)
        self.assertIn("cache_management", cfg)
        service_config = cfg.get("service_config")
        assert isinstance(service_config, dict)
        self.assertFalse(service_config.get("auto_initialize"))

    def test_config_manager_fallback(self) -> None:
        """config_manager 异常时应回退默认配置"""
        from zservices.visualization.visualization_manager import VisualizationManager

        class BoomConfig:
            def get_config(self, *_args: object, **_kwargs: object) -> dict[str, object]:
                raise RuntimeError("boom")

        manager = VisualizationManager(config_manager=BoomConfig())
        cfg = manager._config
        assert isinstance(cfg, dict)

        service_config = cfg.get("service_config")
        health_check = cfg.get("health_check")
        assert isinstance(service_config, dict)
        assert isinstance(health_check, dict)
        self.assertEqual(service_config.get("retry_attempts"), 3)
        self.assertEqual(health_check.get("failure_threshold"), 3)


if __name__ == "__main__":
    unittest.main()
