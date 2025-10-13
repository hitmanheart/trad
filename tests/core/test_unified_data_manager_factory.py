"""统一数据管理器工厂测�?
测试UnifiedDataManagerFactory的工厂模式实现，包括�?- SingletonFactory基类继承
- 多实例管�?- 线程安全
- 配置管理
"""

import threading
import unittest
from unittest.mock import MagicMock, patch

from zinfra.persistence.unified_data_manager_factory import (
    UnifiedDataManagerFactory,
    get_unified_data_manager_factory,
    reset_unified_data_manager_factory,
)


class TestUnifiedDataManagerFactory(unittest.TestCase):
    """测试UnifiedDataManagerFactory�?""

    def setUp(self):
        """测试前重置工厂状�?""
        reset_unified_data_manager_factory()

    def tearDown(self):
        """测试后重置工厂状�?""
        reset_unified_data_manager_factory()

    @patch('zinfra.persistence.unified_data_manager.UnifiedDataManager')
    def test_singleton_factory_pattern(self, mock_manager_class):
        """测试单例工厂模式"""
        mock_instance = MagicMock()
        mock_manager_class.return_value = mock_instance
        
        # 测试单例实例获取 - 直接从工厂类获取业务实例
        instance1 = UnifiedDataManagerFactory.get_instance()
        instance2 = UnifiedDataManagerFactory.get_instance()
        
        # 验证单例行为
        self.assertIs(instance1, instance2)
        
    @patch('zinfra.persistence.unified_data_manager_factory.UnifiedDataManager')
    def test_multi_instance_management(self, mock_class):
        """测试多实例管�?""
        # 为每次调用返回不同的Mock实例
        mock_instance1 = MagicMock()
        mock_instance2 = MagicMock()
        mock_class.side_effect = [mock_instance1, mock_instance2]
        
        # 先清除所有现有实�?        UnifiedDataManagerFactory.clear_instances()
        
        # 创建不同的命名实�?        instance1 = UnifiedDataManagerFactory.get_instance(instance_key="test1")
        instance2 = UnifiedDataManagerFactory.get_instance(instance_key="test2")
        
        # 验证返回不同的实�?        self.assertIsNot(instance1, instance2)
        self.assertEqual(instance1, mock_instance1)
        self.assertEqual(instance2, mock_instance2)
        
        # 验证相同键名返回相同实例
        instance1_again = UnifiedDataManagerFactory.get_instance(instance_key="test1")
        self.assertIs(instance1_again, instance1)
        
    @patch('zinfra.persistence.unified_data_manager_factory.UnifiedDataManager')
    def test_force_new_instance(self, mock_class):
        """测试强制创建新实�?""
        # 为每次调用返回不同的Mock实例
        mock_instance1 = MagicMock()
        mock_instance2 = MagicMock()
        mock_class.side_effect = [mock_instance1, mock_instance2]
        
        # 先清除所有现有实�?        UnifiedDataManagerFactory.clear_instances()
        
        # 创建第一个实�?        instance1 = UnifiedDataManagerFactory.get_instance()
        
        # 强制创建新实�?        instance2 = UnifiedDataManagerFactory.get_instance(force_new=True)
        
        # 验证返回不同的实�?        self.assertIsNot(instance1, instance2)
        self.assertEqual(instance1, mock_instance1)
        self.assertEqual(instance2, mock_instance2)

    def test_thread_safety(self):
        """测试线程安全�?""
        instances = []
        
        def create_instance():
            factory = UnifiedDataManagerFactory()
            with patch('zinfra.persistence.unified_data_manager.UnifiedDataManager') as mock_class:
                mock_instance = MagicMock()
                mock_class.return_value = mock_instance
                instance = factory.get_instance()
                instances.append(instance)

        # 创建多个线程同时获取实例
        threads = []
        for _ in range(10):
            thread = threading.Thread(target=create_instance)
            threads.append(thread)
            thread.start()

        # 等待所有线程完�?        for thread in threads:
            thread.join()

        # 验证所有实例都是同一个（在单例模式下�?        if instances:
            first_instance = instances[0]
            for instance in instances[1:]:
                self.assertIs(instance, first_instance)

    @patch('zinfra.persistence.unified_data_manager_factory.UnifiedDataManager')
    def test_config_management(self, mock_class):
        """测试配置管理"""
        mock_instance = MagicMock()
        mock_class.return_value = mock_instance
        
        # 先清除所有现有实例，确保会创建新实例
        UnifiedDataManagerFactory.clear_instances()
        
        # 使用配置创建实例
        config = {"test_key": "test_value"}
        instance = UnifiedDataManagerFactory.get_instance(config=config)
        
        # 验证UnifiedDataManager被正确调�?        mock_class.assert_called_once()
        call_args = mock_class.call_args
        self.assertIn('config', call_args.kwargs)
        self.assertEqual(call_args.kwargs['config']['test_key'], 'test_value')
        
        # 验证返回的是Mock实例
        self.assertEqual(instance, mock_instance)

    def test_clear_instances(self):
        """测试清除实例"""
        with patch('zinfra.persistence.unified_data_manager_factory.UnifiedDataManager') as mock_class:
            mock_instance = MagicMock()
            mock_class.return_value = mock_instance
            
            # 先清除所有现有实�?            UnifiedDataManagerFactory.clear_instances()
            
            # 创建一些实�?            UnifiedDataManagerFactory.get_instance(instance_key="test1")
            UnifiedDataManagerFactory.get_instance(instance_key="test2")
            UnifiedDataManagerFactory.get_instance()  # 单例实例
            
            # 验证实例存在
            self.assertEqual(UnifiedDataManagerFactory.get_instance_count(), 3)
            
            # 清除所有实�?            UnifiedDataManagerFactory.clear_instances()
            
            # 验证实例已清�?            self.assertEqual(UnifiedDataManagerFactory.get_instance_count(), 0)
            self.assertEqual(len(UnifiedDataManagerFactory.get_instance_keys()), 0)

    def test_get_instance_keys(self):
        """测试获取实例键名"""
        with patch('zinfra.persistence.unified_data_manager_factory.UnifiedDataManager') as mock_class:
            mock_instance = MagicMock()
            mock_class.return_value = mock_instance
            
            # 先清除所有现有实�?            UnifiedDataManagerFactory.clear_instances()
            
            # 创建命名实例
            UnifiedDataManagerFactory.get_instance(instance_key="test1")
            UnifiedDataManagerFactory.get_instance(instance_key="test2")
            
            # 验证键名
            keys = UnifiedDataManagerFactory.get_instance_keys()
            self.assertIn("test1", keys)
            self.assertIn("test2", keys)
            self.assertEqual(len(keys), 2)


class TestGlobalFactoryFunctions(unittest.TestCase):
    """测试全局工厂函数"""

    def setUp(self):
        """测试前重置工厂状�?""
        reset_unified_data_manager_factory()

    def tearDown(self):
        """测试后重置工厂状�?""
        reset_unified_data_manager_factory()

    def test_get_unified_data_manager_factory_singleton(self):
        """测试全局工厂函数的单例行�?""
        factory1 = get_unified_data_manager_factory()
        factory2 = get_unified_data_manager_factory()
        
        # 验证返回同一个实�?        self.assertIs(factory1, factory2)

    def test_reset_unified_data_manager_factory(self):
        """测试重置全局工厂"""
        # 获取工厂实例
        factory1 = get_unified_data_manager_factory()
        
        # 重置工厂
        reset_unified_data_manager_factory()
        
        # 再次获取工厂实例
        factory2 = get_unified_data_manager_factory()
        
        # 验证是新的实�?        self.assertIsNot(factory1, factory2)

    def test_thread_safe_global_factory(self):
        """测试全局工厂的线程安全�?""
        factories = []
        
        def get_factory():
            factory = get_unified_data_manager_factory()
            factories.append(factory)

        # 创建多个线程同时获取工厂
        threads = []
        for _ in range(10):
            thread = threading.Thread(target=get_factory)
            threads.append(thread)
            thread.start()

        # 等待所有线程完�?        for thread in threads:
            thread.join()

        # 验证所有工厂都是同一个实�?        first_factory = factories[0]
        for factory in factories[1:]:
            self.assertIs(factory, first_factory)


if __name__ == "__main__":
    unittest.main()
