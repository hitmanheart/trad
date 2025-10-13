"""
可视化管理器工厂单元测试

测试可视化管理器工厂的创建、配置管理和单例行为�?"""

import unittest
from unittest.mock import Mock, patch

from tests.base.base_test_case import BaseTestCase
from zinfra.base.factory_base import SingletonFactory
from zservices.visualization.visualization_manager import VisualizationManager
from zservices.visualization.visualization_manager_factory import (
    VisualizationManagerFactory,
    get_visualization_manager,
    get_visualization_manager_factory,
)


class TestVisualizationManagerFactory(BaseTestCase):
    """可视化管理器工厂单元测试"""
    
    def setup_method(self, method=None) -> None:
        """测试前设�?""
        super().setup_method(method)
        
        # 重置工厂实例
        if hasattr(VisualizationManagerFactory, '_instance'):
            VisualizationManagerFactory._instance = None
            
        # 创建测试配置
        self.test_config = {
            "visualization_manager": {
                "service_config": {
                    "theme": {
                        "primary_color": "#1f77b4",
                        "background_color": "#ffffff"
                    },
                    "charts": {
                        "default_width": 800,
                        "default_height": 600
                    },
                    "cache": {
                        "enabled": True,
                        "ttl": 300
                    }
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
        }
        
        # 创建模拟配置管理�?        self.mock_config_manager = Mock()
        self.mock_config_manager.get_config.return_value = self.test_config["visualization_manager"]
        
    def test_factory_inheritance(self):
        """测试工厂继承关系"""
        factory = VisualizationManagerFactory.get_instance()
        
        # 验证继承关系
        self.assertIsInstance(factory, SingletonFactory)
        self.assertIsInstance(factory, VisualizationManagerFactory)
        
    def test_factory_singleton_behavior(self):
        """测试工厂单例行为"""
        # 获取第一个实�?        factory1 = VisualizationManagerFactory.get_instance()
        
        # 获取第二个实�?        factory2 = VisualizationManagerFactory.get_instance()
        
        # 验证是同一个实�?        self.assertIs(factory1, factory2)
        
    def test_create_instance_default(self):
        """测试默认创建实例"""
        factory = VisualizationManagerFactory.get_instance()
        
        # 创建管理器实�?        manager = factory.get_instance()
        
        # 验证实例类型
        self.assertIsInstance(manager, VisualizationManager)
        self.assertTrue(manager.is_initialized)
        
    def test_create_instance_with_config(self):
        """测试带配置创建实�?""
        factory = VisualizationManagerFactory.get_instance()
        
        # 使用配置创建实例
        manager = factory.get_instance(
            config=self.test_config["visualization_manager"]
        )
        
        # 验证实例
        self.assertIsInstance(manager, VisualizationManager)
        self.assertTrue(manager.is_initialized)
        
    def test_create_instance_with_config_manager(self):
        """测试带配置管理器创建实例"""
        factory = VisualizationManagerFactory.get_instance()
        
        # 使用配置管理器创建实�?        manager = factory.get_instance(
            config_manager=self.mock_config_manager
        )
        
        # 验证实例
        self.assertIsInstance(manager, VisualizationManager)
        self.assertTrue(manager.is_initialized)
        
        # 验证配置管理器被调用
        self.mock_config_manager.get_config.assert_called()
        
    def test_create_instance_failure(self):
        """测试创建实例失败"""
        factory = VisualizationManagerFactory.get_instance()
        
        # 模拟创建失败
        with patch('zservices.visualization.visualization_manager.VisualizationManager') as mock_manager:
            mock_manager.side_effect = Exception("创建失败")
            
            # 创建实例应该抛出异常
            with self.assertRaises(Exception) as context:
                factory.get_instance()
                
            self.assertIn("创建失败", str(context.exception))
            
    def test_get_manager_config(self):
        """测试获取管理器配�?""
        factory = VisualizationManagerFactory.get_instance()
        
        # 设置工厂配置
        factory._config = self.test_config
        
        # 获取管理器配�?        manager_config = factory.get_manager_config()
        
        # 验证配置
        self.assertEqual(manager_config, self.test_config["visualization_manager"])
        
    def test_get_manager_config_empty(self):
        """测试获取空管理器配置"""
        factory = VisualizationManagerFactory.get_instance()
        
        # 获取管理器配置（无配置时�?        manager_config = factory.get_manager_config()
        
        # 验证返回空字�?        self.assertEqual(manager_config, {})
        
    def test_validate_manager_config_valid(self):
        """测试验证有效管理器配�?""
        factory = VisualizationManagerFactory.get_instance()
        
        valid_config = {
            "service_config": {
                "theme": {"primary_color": "#1f77b4"},
                "charts": {"default_width": 800},
                "cache": {"enabled": True}
            },
            "performance_monitoring": {
                "enabled": True,
                "metrics_interval": 60
            },
            "health_check": {
                "enabled": True,
                "check_interval": 30
            },
            "cache_management": {
                "auto_cleanup": True,
                "cleanup_interval": 300
            }
        }
        
        # 验证配置
        is_valid = factory.validate_manager_config(valid_config)
        self.assertTrue(is_valid)
        
    def test_validate_manager_config_invalid(self):
        """测试验证无效管理器配�?""
        factory = VisualizationManagerFactory.get_instance()
        
        # 缺少必需节的配置
        invalid_config = {
            "service_config": {
                "theme": {"primary_color": "#1f77b4"}
            }
            # 缺少 performance_monitoring, health_check, cache_management �?        }
        
        # 验证配置
        is_valid = factory.validate_manager_config(invalid_config)
        self.assertFalse(is_valid)
        
    def test_validate_manager_config_invalid_types(self):
        """测试验证无效类型的管理器配置"""
        factory = VisualizationManagerFactory.get_instance()
        
        invalid_config = {
            "service_config": "invalid_service_config",  # 应该是字�?            "performance_monitoring": {
                "enabled": "invalid_boolean",  # 应该是布尔�?                "metrics_interval": "invalid_interval"  # 应该是数�?            },
            "health_check": {
                "enabled": "invalid_boolean",  # 应该是布尔�?                "check_interval": "invalid_interval"  # 应该是数�?            },
            "cache_management": {
                "auto_cleanup": "invalid_boolean",  # 应该是布尔�?                "cleanup_interval": "invalid_interval"  # 应该是数�?            }
        }
        
        # 验证配置
        is_valid = factory.validate_manager_config(invalid_config)
        self.assertFalse(is_valid)
        
    def test_reset_manager(self):
        """测试重置管理�?""
        factory = VisualizationManagerFactory.get_instance()
        
        # 创建管理器实�?        manager1 = factory.get_instance()
        
        # 重置管理�?        factory.reset_manager()
        
        # 创建新的管理器实�?        manager2 = factory.get_instance()
        
        # 验证是不同的实例
        self.assertIsNot(manager1, manager2)
        
    def test_reset_manager_with_cleanup(self):
        """测试带清理的重置管理�?""
        factory = VisualizationManagerFactory.get_instance()
        
        # 创建带清理方法的模拟管理�?        mock_manager = Mock()
        mock_manager.cleanup = Mock()
        
        # 设置工厂实例
        factory._instance = mock_manager
        
        # 重置管理�?        factory.reset_manager()
        
        # 验证清理方法被调�?        mock_manager.cleanup.assert_called_once()
        
    def test_factory_logging(self):
        """测试工厂日志记录"""
        factory = VisualizationManagerFactory.get_instance()
        
        # 验证日志记录器存�?        self.assertIsNotNone(factory._logger)
        
        # 创建实例时应该记录日�?        with patch.object(factory._logger, 'info') as mock_info:
            factory.get_instance()
            
            # 验证日志被记�?            mock_info.assert_called()
            
    def test_factory_error_handling(self):
        """测试工厂错误处理"""
        factory = VisualizationManagerFactory.get_instance()
        
        # 模拟配置验证失败
        with patch.object(factory, 'validate_manager_config', return_value=False):
            with patch.object(factory._logger, 'error') as mock_error:
                # 创建实例应该记录错误
                factory.get_instance()
                
                # 验证错误日志被记�?                mock_error.assert_called()


class TestVisualizationManagerFactoryConvenience(BaseTestCase):
    """可视化管理器工厂便捷函数测试"""
    
    def setup_method(self, method=None) -> None:
        """测试前设�?""
        super().setup_method(method)
        
        # 重置工厂实例
        if hasattr(VisualizationManagerFactory, '_instance'):
            VisualizationManagerFactory._instance = None
            
    def test_get_visualization_manager_factory(self):
        """测试获取可视化管理器工厂函数"""
        # 获取工厂实例
        factory = get_visualization_manager_factory()
        
        # 验证实例类型
        self.assertIsInstance(factory, VisualizationManagerFactory)
        
        # 验证单例行为
        factory2 = get_visualization_manager_factory()
        self.assertIs(factory, factory2)
        
    def test_get_visualization_manager_default(self):
        """测试获取可视化管理器函数（默认参数）"""
        # 获取管理器实�?        manager = get_visualization_manager()
        
        # 验证实例类型
        self.assertIsInstance(manager, VisualizationManager)
        self.assertTrue(manager.is_initialized)
        
    def test_get_visualization_manager_with_config(self):
        """测试获取可视化管理器函数（带配置�?""
        test_config = {
            "service_config": {
                "theme": {"primary_color": "#ff0000"},
                "charts": {"default_width": 1000}
            },
            "performance_monitoring": {"enabled": False}
        }
        
        # 获取管理器实�?        manager = get_visualization_manager(config=test_config)
        
        # 验证实例类型
        self.assertIsInstance(manager, VisualizationManager)
        self.assertTrue(manager.is_initialized)
        
    def test_get_visualization_manager_with_config_manager(self):
        """测试获取可视化管理器函数（带配置管理器）"""
        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = {}
        
        # 获取管理器实�?        manager = get_visualization_manager(config_manager=mock_config_manager)
        
        # 验证实例类型
        self.assertIsInstance(manager, VisualizationManager)
        self.assertTrue(manager.is_initialized)
        
    def test_get_visualization_manager_with_kwargs(self):
        """测试获取可视化管理器函数（带额外参数�?""
        # 获取管理器实�?        manager = get_visualization_manager(
            custom_param="test_value",
            another_param=123
        )
        
        # 验证实例类型
        self.assertIsInstance(manager, VisualizationManager)
        self.assertTrue(manager.is_initialized)


class TestVisualizationManagerFactoryIntegration(BaseTestCase):
    """可视化管理器工厂集成测试"""
    
    def setup_method(self, method=None) -> None:
        """测试前设�?""
        super().setup_method(method)
        
        # 重置工厂实例
        if hasattr(VisualizationManagerFactory, '_instance'):
            VisualizationManagerFactory._instance = None
            
    def test_factory_manager_integration(self):
        """测试工厂与管理器的集�?""
        # 获取工厂
        factory = get_visualization_manager_factory()
        
        # 创建管理�?        manager = factory.get_instance()
        
        # 验证管理器功�?        self.assertTrue(manager.is_initialized)
        
        # 获取管理器状�?        status = manager.get_service_status()
        self.assertIsInstance(status, dict)
        self.assertIn("manager_name", status)
        
        # 测试管理器功�?        service = manager.get_visualization_service()
        self.assertIsNotNone(service)
        
    def test_multiple_factory_calls(self):
        """测试多次工厂调用"""
        # 多次获取工厂实例
        factories = [get_visualization_manager_factory() for _ in range(5)]
        
        # 验证都是同一个实�?        for factory in factories[1:]:
            self.assertIs(factories[0], factory)
            
        # 多次获取管理器实�?        managers = [get_visualization_manager() for _ in range(5)]
        
        # 验证都是同一个实例（单例行为�?        for manager in managers[1:]:
            self.assertIs(managers[0], manager)
            
    def test_factory_configuration_persistence(self):
        """测试工厂配置持久�?""
        factory = get_visualization_manager_factory()
        
        # 设置配置
        test_config = {
            "visualization_manager": {
                "service_config": {"theme": {"primary_color": "#00ff00"}}
            }
        }
        factory._config = test_config
        
        # 获取新的工厂实例（应该是同一个）
        factory2 = get_visualization_manager_factory()
        
        # 验证配置持久�?        self.assertIs(factory, factory2)
        self.assertEqual(factory2._config, test_config)
        
    def test_factory_manager_service_chain(self):
        """测试工厂-管理�?服务�?""
        # 获取工厂
        factory = get_visualization_manager_factory()
        
        # 创建管理�?        manager = factory.get_instance()
        
        # 获取服务
        service = manager.get_visualization_service()
        
        # 验证整个链条
        self.assertIsInstance(factory, VisualizationManagerFactory)
        self.assertIsInstance(manager, VisualizationManager)
        self.assertIsNotNone(service)
        
        # 测试服务功能
        if service:
            status = service.get_service_status()
            self.assertIsInstance(status, dict)


if __name__ == "__main__":
    unittest.main(verbosity=2)
