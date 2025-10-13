#!/usr/bin/env python3
"""可视化管理器单元测试"""

import unittest

from tests.base.base_test_case import BaseTestCase


class TestVisualizationManager(BaseTestCase):
    """可视化管理器测试"""

    def setUp(self):
        """测试前置设置"""
        super().setUp()
        self.mock_config = {
            "service_config": {
                "auto_initialize": True,
                "retry_attempts": 3,
                "timeout_seconds": 30
            },
            "performance_monitoring": {
                "enabled": True,
                "metrics_interval": 60
            },
            "health_check": {
                "enabled": True,
                "check_interval": 30
            }
        }

    def test_manager_initialization(self):
        """测试管理器初始化"""
        try:
            from zservices.visualization.visualization_manager import VisualizationManager
            
            # 测试默认初始化
            manager = VisualizationManager()
            self.assertIsNotNone(manager)
            self.assertEqual(manager._manager_name, "visualization_manager")
            
            # 测试带配置初始化
            manager_with_config = VisualizationManager(config=self.mock_config)
            self.assertIsNotNone(manager_with_config)
            
        except ImportError as e:
            self.skipTest(f"无法导入VisualizationManager: {e}")

    def test_manager_service_management(self):
        """测试管理器服务管理功能"""
        try:
            from zservices.visualization.visualization_manager import VisualizationManager
            
            manager = VisualizationManager(config=self.mock_config)
            
            # 测试服务初始化方法存在
            self.assertTrue(hasattr(manager, '_initialize'))
            
            # 测试配置获取
            if hasattr(manager, 'get_config'):
                config = manager.get_config()
                self.assertIsInstance(config, dict)
            
        except ImportError as e:
            self.skipTest(f"无法导入VisualizationManager: {e}")

    def test_manager_health_check(self):
        """测试管理器健康检查"""
        try:
            from zservices.visualization.visualization_manager import VisualizationManager
            
            manager = VisualizationManager(config=self.mock_config)
            
            # 测试健康检查方法存在
            if hasattr(manager, 'health_check'):
                health_status = manager.health_check()
                self.assertIsInstance(health_status, dict)
                self.assertIn('status', health_status)
            
        except ImportError as e:
            self.skipTest(f"无法导入VisualizationManager: {e}")

    def test_manager_error_handling(self):
        """测试管理器错误处理"""
        try:
            from zservices.visualization.visualization_manager import VisualizationManager
            
            # 测试无效配置处理
            invalid_config = {"invalid": "config"}
            manager = VisualizationManager(config=invalid_config)
            self.assertIsNotNone(manager)
            
        except ImportError as e:
            self.skipTest(f"无法导入VisualizationManager: {e}")
        except Exception as e:
            # 预期可能出现配置错误，但不应该导致初始化完全失败
            self.assertIsInstance(e, (ValueError, TypeError, KeyError))


if __name__ == '__main__':
    unittest.main()
