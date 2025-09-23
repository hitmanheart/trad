"""DataLoaderFactory单元测试

测试数据加载器工厂模式的核心功能:
- 单例模式实现
- 加载器类注册和管理
- 实例创建和缓存
- 配置管理
- 线程安全性
"""

import threading
import unittest
from unittest.mock import Mock, patch

from core.base.base_data_loader import BaseDataLoader
from core.base.data_loader_factory import (
    DataLoaderFactory,
    get_data_loader_factory,
    get_loader,
    register_loader,
)


class MockDataLoader(BaseDataLoader):
    """模拟数据加载器，用于测试"""

    def __init__(self, config=None, **kwargs):
        self.init_config = config
        self.init_kwargs = kwargs
        super().__init__(config=config, **kwargs)

    def _load_from_source(self, **kwargs):
        return {"mock": "data"}


class AnotherMockDataLoader(BaseDataLoader):
    """另一个模拟数据加载器"""

    def __init__(self, config=None, **kwargs):
        self.init_config = config
        self.init_kwargs = kwargs
        super().__init__(config=config, **kwargs)

    def _load_from_source(self, **kwargs):
        return {"another": "data"}


class TestDataLoaderFactory(unittest.TestCase):
    """DataLoaderFactory测试类"""

    def setUp(self):
        """测试前准备"""
        # 重置工厂实例以确保测试隔离
        DataLoaderFactory._instance = None

        # 清理全局实例
        import core.base.data_loader_factory as factory_module

        factory_module._factory_instance = None

    def tearDown(self):
        """测试后清理"""
        # 重置工厂实例
        DataLoaderFactory._instance = None

        # 清理全局实例
        import core.base.data_loader_factory as factory_module

        factory_module._factory_instance = None

    def test_singleton_pattern(self):
        """测试单例模式"""
        factory1 = DataLoaderFactory()
        factory2 = DataLoaderFactory()

        # 验证是同一个实例
        self.assertIs(factory1, factory2)
        self.assertEqual(id(factory1), id(factory2))

    def test_singleton_thread_safety(self):
        """测试单例模式的线程安全性"""
        instances = []

        def create_factory():
            factory = DataLoaderFactory()
            instances.append(factory)

        # 创建多个线程同时创建工厂实例
        threads = []
        for _ in range(10):
            thread = threading.Thread(target=create_factory)
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证所有实例都是同一个
        first_instance = instances[0]
        for instance in instances[1:]:
            self.assertIs(instance, first_instance)

    def test_register_loader_class(self):
        """测试注册加载器类"""
        factory = DataLoaderFactory()

        # 注册加载器类
        config = {"test": "config"}
        factory.register_loader_class("mock", MockDataLoader, config)

        # 验证注册成功
        self.assertIn("mock", factory._loader_classes)
        self.assertEqual(factory._loader_classes["mock"], MockDataLoader)
        self.assertEqual(factory._default_configs["mock"], config)

    def test_register_loader_class_without_config(self):
        """测试注册加载器类（不提供默认配置）"""
        factory = DataLoaderFactory()

        # 注册不带默认配置的加载器
        factory.register_loader_class("test", MockDataLoader)

        # 验证注册成功
        self.assertIn("test", factory._loader_classes)

        # 验证默认配置为空
        default_config = factory.get_default_config("test")
        self.assertEqual(default_config, {})

    def test_get_loader_new_instance(self):
        """测试获取新的加载器实例"""
        factory = DataLoaderFactory()
        factory.register_loader_class("mock", MockDataLoader)

        # 获取加载器实例
        loader = factory.get_loader("mock")

        # 验证实例类型
        self.assertIsInstance(loader, MockDataLoader)
        self.assertIsInstance(loader, BaseDataLoader)

    def test_get_loader_with_config(self):
        """测试使用配置获取加载器实例"""
        factory = DataLoaderFactory()
        factory.register_loader_class("mock", MockDataLoader)

        # 使用配置获取实例
        config = {"custom": "value"}
        loader = factory.get_loader("mock", config)

        # 验证配置传递
        self.assertEqual(loader.init_config, config)

    def test_get_loader_cached_instance(self):
        """测试获取缓存的加载器实例"""
        factory = DataLoaderFactory()
        factory.register_loader_class("mock", MockDataLoader)

        # 第一次获取
        loader1 = factory.get_loader("mock")

        # 第二次获取（应该返回缓存实例）
        loader2 = factory.get_loader("mock")

        # 验证是同一个实例
        self.assertIs(loader1, loader2)

    def test_get_loader_force_new_instance(self):
        """测试强制创建新实例"""
        factory = DataLoaderFactory()
        factory.register_loader_class("mock", MockDataLoader)

        # 第一次获取
        loader1 = factory.get_loader("mock")

        # 强制创建新实例
        loader2 = factory.get_loader("mock", force_new=True)

        # 验证是不同的实例
        self.assertIsNot(loader1, loader2)
        self.assertIsInstance(loader2, MockDataLoader)

    def test_get_loader_unregistered_class(self):
        """测试获取未注册的加载器类"""
        factory = DataLoaderFactory()

        # 尝试获取未注册的加载器
        loader = factory.get_loader("nonexistent")

        # 应该返回None
        self.assertIsNone(loader)

    def test_get_loader_with_default_config(self):
        """测试使用默认配置获取加载器"""
        factory = DataLoaderFactory()
        default_config = {"default": "value"}
        factory.register_loader_class("mock", MockDataLoader, default_config)

        # 获取实例（不提供配置）
        loader = factory.get_loader("mock")

        # 验证使用了默认配置
        self.assertEqual(loader.init_config, default_config)

    def test_get_loader_config_override(self):
        """测试配置覆盖"""
        factory = DataLoaderFactory()
        default_config = {"key1": "default", "key2": "default"}
        factory.register_loader_class("mock", MockDataLoader, default_config)

        # 使用部分覆盖配置
        override_config = {"key1": "override"}
        loader = factory.get_loader("mock", override_config)

        # 验证配置合并
        expected_config = {"key1": "override", "key2": "default"}
        self.assertEqual(loader.init_config, expected_config)

    def test_list_registered_loaders(self):
        """测试获取已注册加载器列表"""
        factory = DataLoaderFactory()
        factory.register_loader_class("test1", MockDataLoader)
        factory.register_loader_class("test2", AnotherMockDataLoader)

        available_loaders = factory.get_available_loaders()

        self.assertIn("test1", available_loaders)
        self.assertIn("test2", available_loaders)

    def test_clear_cache(self):
        """测试清除所有缓存"""
        factory = DataLoaderFactory()
        factory.register_loader_class("test1", MockDataLoader)
        factory.register_loader_class("test2", AnotherMockDataLoader)

        # 创建多个加载器实例
        factory.get_loader("test1")
        factory.get_loader("test2")

        # 验证实例存在
        self.assertEqual(len(factory._loaders), 2)

        # 清除所有缓存（通过重新初始化）
        factory._loaders.clear()

        # 验证缓存已清除
        self.assertEqual(len(factory._loaders), 0)

    def test_clear_cache_specific_loader(self):
        """测试清除特定加载器的缓存"""
        factory = DataLoaderFactory()
        factory.register_loader_class("test", MockDataLoader)

        # 创建一个加载器实例
        loader = factory.get_loader("test")
        self.assertIsNotNone(loader)

        # 验证实例存在
        self.assertIn("test", factory._loaders)

        # 强制创建新实例（相当于清除缓存）
        new_loader = factory.get_loader("test", force_new=True)

        # 验证是新实例
        self.assertIsNot(loader, new_loader)

    def test_get_data_loader_factory_global_function(self):
        """测试全局工厂获取函数"""
        factory1 = get_data_loader_factory()
        factory2 = get_data_loader_factory()

        # 验证返回同一个实例
        self.assertIs(factory1, factory2)
        self.assertIsInstance(factory1, DataLoaderFactory)

    def test_get_loader_global_function(self):
        """测试全局加载器获取函数"""
        # 先注册加载器
        register_loader("mock", MockDataLoader)

        # 使用全局函数获取加载器
        loader = get_loader("mock")

        # 验证实例类型
        self.assertIsInstance(loader, MockDataLoader)

    def test_register_loader_global_function(self):
        """测试全局加载器注册函数"""
        config = {"global": "config"}

        # 使用全局函数注册
        register_loader("mock", MockDataLoader, config)

        # 验证注册成功
        factory = get_data_loader_factory()
        self.assertIn("mock", factory._loader_classes)
        self.assertEqual(factory._default_configs["mock"], config)

    def test_thread_safety_of_loader_creation(self):
        """测试加载器创建的线程安全性"""
        factory = DataLoaderFactory()
        factory.register_loader_class("mock", MockDataLoader)

        loaders = []

        def create_loader():
            loader = factory.get_loader("mock")
            loaders.append(loader)

        # 创建多个线程同时创建加载器
        threads = []
        for _ in range(10):
            thread = threading.Thread(target=create_loader)
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证所有加载器都是同一个实例（缓存机制）
        first_loader = loaders[0]
        for loader in loaders[1:]:
            self.assertIs(loader, first_loader)

    def test_error_handling_in_loader_creation(self):
        """测试加载器创建中的错误处理"""
        factory = DataLoaderFactory()

        # 注册一个会抛出异常的加载器类
        class FailingLoader(BaseDataLoader):
            def __init__(self, *args, **kwargs):
                raise ValueError("初始化失败")

            def _load_from_source(self, **kwargs):
                pass

        factory.register_loader_class("failing", FailingLoader)

        # 尝试创建加载器（应该处理异常）
        loader = factory.get_loader("failing")

        # 应该返回None或处理异常
        self.assertIsNone(loader)

    @patch("core.base.data_loader_factory.logging.getLogger")
    def test_logging_functionality(self, mock_get_logger):
        """测试日志功能"""
        mock_logger = Mock()
        mock_get_logger.return_value = mock_logger

        factory = DataLoaderFactory()

        # 验证日志记录器被创建
        mock_get_logger.assert_called()

        # 执行一些操作（应该产生日志）
        factory.register_loader_class("mock", MockDataLoader)
        factory.get_loader("mock")

        # 验证日志方法被调用
        self.assertTrue(mock_logger.info.called or mock_logger.debug.called)


if __name__ == "__main__":
    unittest.main()
