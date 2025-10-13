"""
可视化服务工厂单元测�?
测试可视化服务工厂的创建、配置管理和单例行为�?"""

import unittest
from unittest.mock import Mock, patch

from tests.base.base_test_case import BaseTestCase
from zinfra.base.factory_base import SingletonFactory
from zservices.visualization.visualization_service import VisualizationService
from zservices.visualization.visualization_service_factory import (
    VisualizationServiceFactory,
    get_visualization_service,
    get_visualization_service_factory,
)


class TestVisualizationServiceFactory(BaseTestCase):
    """可视化服务工厂单元测�?""
    
    def setup_method(self, method=None) -> None:
        """测试前设�?""
        super().setup_method(method)
        
        # 重置工厂实例
        if hasattr(VisualizationServiceFactory, '_instance'):
            VisualizationServiceFactory._instance = None
            
        # 创建测试配置
        self.test_config = {
            "visualization_service": {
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
            }
        }
        
        # 创建模拟配置管理�?        self.mock_config_manager = Mock()
        self.mock_config_manager.get_config.return_value = self.test_config["visualization_service"]
        
    def test_factory_inheritance(self):
        """测试工厂继承关系"""
        factory = VisualizationServiceFactory.get_instance()
        
        # 验证继承关系
        self.assertIsInstance(factory, SingletonFactory)
        self.assertIsInstance(factory, VisualizationServiceFactory)
        
    def test_factory_singleton_behavior(self):
        """测试工厂单例行为"""
        # 获取第一个实�?        factory1 = VisualizationServiceFactory.get_instance()
        
        # 获取第二个实�?        factory2 = VisualizationServiceFactory.get_instance()
        
        # 验证是同一个实�?        self.assertIs(factory1, factory2)
        
    def test_create_instance_default(self):
        """测试默认创建实例"""
        factory = VisualizationServiceFactory.get_instance()
        
        # 创建服务实例
        service = factory.get_instance()
        
        # 验证实例类型
        self.assertIsInstance(service, VisualizationService)
        self.assertTrue(service.is_initialized)
        
    def test_create_instance_with_config(self):
        """测试带配置创建实�?""
        factory = VisualizationServiceFactory.get_instance()
        
        # 使用配置创建实例
        service = factory.get_instance(
            config=self.test_config["visualization_service"]
        )
        
        # 验证实例
        self.assertIsInstance(service, VisualizationService)
        self.assertTrue(service.is_initialized)
        
    def test_create_instance_with_config_manager(self):
        """测试带配置管理器创建实例"""
        factory = VisualizationServiceFactory.get_instance()
        
        # 使用配置管理器创建实�?        service = factory.get_instance(
            config_manager=self.mock_config_manager
        )
        
        # 验证实例
        self.assertIsInstance(service, VisualizationService)
        self.assertTrue(service.is_initialized)
        
        # 验证配置管理器被调用
        self.mock_config_manager.get_config.assert_called()
        
    def test_create_instance_failure(self):
        """测试创建实例失败"""
        factory = VisualizationServiceFactory.get_instance()
        
        # 模拟创建失败
        with patch('zservices.visualization.visualization_service.VisualizationService') as mock_service:
            mock_service.side_effect = Exception("创建失败")
            
            # 创建实例应该抛出异常
            with self.assertRaises(Exception) as context:
                factory.get_instance()
                
            self.assertIn("创建失败", str(context.exception))
            
    def test_get_service_config(self):
        """测试获取服务配置"""
        factory = VisualizationServiceFactory.get_instance()
        
        # 设置工厂配置
        factory._config = self.test_config
        
        # 获取服务配置
        service_config = factory.get_service_config()
        
        # 验证配置
        self.assertEqual(service_config, self.test_config["visualization_service"])
        
    def test_get_service_config_empty(self):
        """测试获取空服务配�?""
        factory = VisualizationServiceFactory.get_instance()
        
        # 获取服务配置（无配置时）
        service_config = factory.get_service_config()
        
        # 验证返回空字�?        self.assertEqual(service_config, {})
        
    def test_validate_service_config_valid(self):
        """测试验证有效服务配置"""
        factory = VisualizationServiceFactory.get_instance()
        
        valid_config = {
            "theme": {
                "primary_color": "#1f77b4"
            },
            "charts": {
                "default_width": 800,
                "default_height": 600
            },
            "cache": {
                "enabled": True,
                "ttl": 300
            },
            "export": {
                "default_format": "png"
            }
        }
        
        # 验证配置
        is_valid = factory.validate_service_config(valid_config)
        self.assertTrue(is_valid)
        
    def test_validate_service_config_invalid(self):
        """测试验证无效服务配置"""
        factory = VisualizationServiceFactory.get_instance()
        
        # 缺少必需节的配置
        invalid_config = {
            "theme": {
                "primary_color": "#1f77b4"
            }
            # 缺少 charts, cache, export �?        }
        
        # 验证配置
        is_valid = factory.validate_service_config(invalid_config)
        self.assertFalse(is_valid)
        
    def test_validate_service_config_invalid_types(self):
        """测试验证无效类型的服务配�?""
        factory = VisualizationServiceFactory.get_instance()
        
        invalid_config = {
            "theme": "invalid_theme",  # 应该是字�?            "charts": {
                "default_width": "invalid_width"  # 应该是数�?            },
            "cache": {
                "enabled": "invalid_boolean",  # 应该是布尔�?                "ttl": "invalid_ttl"  # 应该是数�?            },
            "export": {
                "default_format": 123  # 应该是字符串
            }
        }
        
        # 验证配置
        is_valid = factory.validate_service_config(invalid_config)
        self.assertFalse(is_valid)
        
    def test_reset_service(self):
        """测试重置服务"""
        factory = VisualizationServiceFactory.get_instance()
        
        # 创建服务实例
        service1 = factory.get_instance()
        
        # 重置服务
        factory.reset_service()
        
        # 创建新的服务实例
        service2 = factory.get_instance()
        
        # 验证是不同的实例
        self.assertIsNot(service1, service2)
        
    def test_reset_service_with_cleanup(self):
        """测试带清理的重置服务"""
        factory = VisualizationServiceFactory.get_instance()
        
        # 创建带清理方法的模拟服务
        mock_service = Mock()
        mock_service.cleanup = Mock()
        
        # 设置工厂实例
        factory._instance = mock_service
        
        # 重置服务
        factory.reset_service()
        
        # 验证清理方法被调�?        mock_service.cleanup.assert_called_once()
        
    def test_factory_logging(self):
        """测试工厂日志记录"""
        factory = VisualizationServiceFactory.get_instance()
        
        # 验证日志记录器存�?        self.assertIsNotNone(factory._logger)
        
        # 创建实例时应该记录日�?        with patch.object(factory._logger, 'info') as mock_info:
            factory.get_instance()
            
            # 验证日志被记�?            mock_info.assert_called()
            
    def test_factory_error_handling(self):
        """测试工厂错误处理"""
        factory = VisualizationServiceFactory.get_instance()
        
        # 模拟配置验证失败
        with patch.object(factory, 'validate_service_config', return_value=False):
            with patch.object(factory._logger, 'error') as mock_error:
                # 创建实例应该记录错误
                factory.get_instance()
                
                # 验证错误日志被记�?                mock_error.assert_called()


class TestVisualizationServiceFactoryConvenience(BaseTestCase):
    """可视化服务工厂便捷函数测�?""
    
    def setup_method(self, method=None) -> None:
        """测试前设�?""
        super().setup_method(method)
        
        # 重置工厂实例
        if hasattr(VisualizationServiceFactory, '_instance'):
            VisualizationServiceFactory._instance = None
            
    def test_get_visualization_service_factory(self):
        """测试获取可视化服务工厂函�?""
        # 获取工厂实例
        factory = get_visualization_service_factory()
        
        # 验证实例类型
        self.assertIsInstance(factory, VisualizationServiceFactory)
        
        # 验证单例行为
        factory2 = get_visualization_service_factory()
        self.assertIs(factory, factory2)
        
    def test_get_visualization_service_default(self):
        """测试获取可视化服务函数（默认参数�?""
        # 获取服务实例
        service = get_visualization_service()
        
        # 验证实例类型
        self.assertIsInstance(service, VisualizationService)
        self.assertTrue(service.is_initialized)
        
    def test_get_visualization_service_with_config(self):
        """测试获取可视化服务函数（带配置）"""
        test_config = {
            "theme": {"primary_color": "#ff0000"},
            "charts": {"default_width": 1000}
        }
        
        # 获取服务实例
        service = get_visualization_service(config=test_config)
        
        # 验证实例类型
        self.assertIsInstance(service, VisualizationService)
        self.assertTrue(service.is_initialized)
        
    def test_get_visualization_service_with_config_manager(self):
        """测试获取可视化服务函数（带配置管理器�?""
        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = {}
        
        # 获取服务实例
        service = get_visualization_service(config_manager=mock_config_manager)
        
        # 验证实例类型
        self.assertIsInstance(service, VisualizationService)
        self.assertTrue(service.is_initialized)
        
    def test_get_visualization_service_with_kwargs(self):
        """测试获取可视化服务函数（带额外参数）"""
        # 获取服务实例
        service = get_visualization_service(
            custom_param="test_value",
            another_param=123
        )
        
        # 验证实例类型
        self.assertIsInstance(service, VisualizationService)
        self.assertTrue(service.is_initialized)


class TestVisualizationServiceFactoryIntegration(BaseTestCase):
    """可视化服务工厂集成测�?""
    
    def setup_method(self, method=None) -> None:
        """测试前设�?""
        super().setup_method(method)
        
        # 重置工厂实例
        if hasattr(VisualizationServiceFactory, '_instance'):
            VisualizationServiceFactory._instance = None
            
    def test_factory_service_integration(self):
        """测试工厂与服务的集成"""
        # 获取工厂
        factory = get_visualization_service_factory()
        
        # 创建服务
        service = factory.get_instance()
        
        # 验证服务功能
        self.assertTrue(service.is_initialized)
        
        # 获取服务状�?        status = service.get_service_status()
        self.assertIsInstance(status, dict)
        self.assertIn("service_name", status)
        
        # 测试缓存功能
        service._set_cache("test_key", "test_value")
        cached_value = service._get_cache("test_key")
        self.assertEqual(cached_value, "test_value")
        
    def test_multiple_factory_calls(self):
        """测试多次工厂调用"""
        # 多次获取工厂实例
        factories = [get_visualization_service_factory() for _ in range(5)]
        
        # 验证都是同一个实�?        for factory in factories[1:]:
            self.assertIs(factories[0], factory)
            
        # 多次获取服务实例
        services = [get_visualization_service() for _ in range(5)]
        
        # 验证都是同一个实例（单例行为�?        for service in services[1:]:
            self.assertIs(services[0], service)
            
    def test_factory_configuration_persistence(self):
        """测试工厂配置持久�?""
        factory = get_visualization_service_factory()
        
        # 设置配置
        test_config = {
            "visualization_service": {
                "theme": {"primary_color": "#00ff00"}
            }
        }
        factory._config = test_config
        
        # 获取新的工厂实例（应该是同一个）
        factory2 = get_visualization_service_factory()
        
        # 验证配置持久�?        self.assertIs(factory, factory2)
        self.assertEqual(factory2._config, test_config)


if __name__ == "__main__":
    unittest.main(verbosity=2)
