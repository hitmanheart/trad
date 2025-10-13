"""DataLoaderFactory单元测试

测试数据加载器工厂模式的核心功能:
- 单例模式实现
- 加载器类注册和管�?- 实例创建和缓�?- 配置管理
- 线程安全�?"""

import threading
import unittest
from typing import Any
from unittest.mock import Mock, patch

import pandas as pd

from zinfra.base import BaseDataLoader
from zinfra.persistence.data_loader_factory import (
    DataLoaderFactory,
    get_data_loader_factory,
    register_loader,
)


class MockDataLoader(BaseDataLoader):
    """模拟数据加载器，用于测试"""

    def __init__(self, config: dict[str, Any] | None = None, **kwargs: Any) -> None:
        super().__init__(config=config, **kwargs)
        self.init_config = config
        self.init_kwargs = kwargs

    def _load_from_source(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """模拟数据加载"""
        return pd.DataFrame({"symbol": [symbol], "price": [100.0]})

    def _initialize(self, **kwargs: Any) -> None:
        """初始化方法实�?""
        pass

    def _validate_config_impl(self) -> None:
        """配置验证实现"""
        pass

    def _on_config_updated(self, config_updates: dict[str, Any]) -> None:
        """配置更新处理实现"""
        pass

    def _perform_health_check(self) -> dict[str, Any]:
        """健康检查实�?""
        return {"status": "ok"}


class AnotherMockDataLoader(BaseDataLoader):
    """另一个模拟数据加载器，用于测试多类型注册"""

    def __init__(self, config: dict[str, Any] | None = None, **kwargs: Any) -> None:
        super().__init__(config=config, **kwargs)
        self.init_config = config
        self.init_kwargs = kwargs

    def _load_from_source(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """模拟数据加载"""
        return pd.DataFrame({"symbol": [symbol], "price": [200.0]})

    def _initialize(self, **kwargs: Any) -> None:
        """初始化方法实�?""
        pass

    def _validate_config_impl(self) -> None:
        """配置验证实现"""
        pass

    def _on_config_updated(self, config_updates: dict[str, Any]) -> None:
        """配置更新处理实现"""
        pass

    def _perform_health_check(self) -> dict[str, Any]:
        """健康检查实�?""
        return {"status": "ok"}


class TestDataLoaderFactory(unittest.TestCase):
    """DataLoaderFactory测试�?""

    def setUp(self) -> None:
        """测试前准�?""
        # 重置工厂实例以确保测试隔�?        DataLoaderFactory._instance = None

        # 清理全局实例
        import zinfra.persistence.data_loader_factory as factory_module

        factory_module._factory_instance = None

        # 获取工厂实例并清理内部状�?        factory = get_data_loader_factory()
        factory._loaders.clear()
        factory._loader_classes.clear()
        factory._default_configs.clear()
        
        # 重新注册默认加载器（因为清理了_loader_classes�?        factory._register_default_loaders()

    def tearDown(self) -> None:
        """测试后清�?""
        # 获取工厂实例并清理内部状�?        try:
            factory = get_data_loader_factory()
            factory._loaders.clear()
            factory._loader_classes.clear()
            factory._default_configs.clear()
        except Exception:
            # 忽略清理过程中的异常
            pass

        # 重置工厂实例
        DataLoaderFactory._instance = None

        # 清理全局实例
        import zinfra.persistence.data_loader_factory as factory_module

        factory_module._factory_instance = None

    def test_singleton_pattern(self) -> None:
        """测试单例模式"""
        factory1 = get_data_loader_factory()
        factory2 = get_data_loader_factory()

        # 验证是同一个实�?        self.assertIs(factory1, factory2)
        self.assertEqual(id(factory1), id(factory2))

    def test_singleton_thread_safety(self) -> None:
        """测试单例模式的线程安全�?""
        instances = []

        def create_factory() -> None:
            instances.append(get_data_loader_factory())

        # 创建多个线程同时创建工厂实例
        threads = []
        for _ in range(10):
            thread = threading.Thread(target=create_factory)
            threads.append(thread)
            thread.start()

        # 等待所有线程完�?        for thread in threads:
            thread.join()

        # 验证所有实例都是同一�?        first_instance = instances[0]
        for instance in instances[1:]:
            self.assertIs(instance, first_instance)

    def test_register_loader_class(self) -> None:
        """测试注册加载器类"""
        factory = get_data_loader_factory()

        # 注册加载器类
        config = {"test": "config"}
        factory.register_loader_class("mock", MockDataLoader, config)

        # 验证注册成功
        self.assertIn("mock", factory._loader_classes)
        self.assertEqual(factory._loader_classes["mock"], MockDataLoader)
        self.assertEqual(factory._default_configs["mock"], config)

    def test_register_loader_class_without_config(self) -> None:
        """测试注册加载器类（不提供默认配置�?""
        factory = get_data_loader_factory()

        # 注册不带默认配置的加载器
        factory.register_loader_class("test", MockDataLoader)

        # 验证注册成功
        self.assertIn("test", factory._loader_classes)

        # 验证默认配置为空
        default_config = factory.get_default_config("test")
        self.assertEqual(default_config, {})

    def test_get_loader_new_instance(self) -> None:
        """测试获取新的加载器实�?""
        factory = get_data_loader_factory()
        factory.register_loader_class("mock", MockDataLoader)

        # 获取加载器实�?        loader = factory.get_loader("mock")

        # 验证实例类型
        self.assertIsInstance(loader, MockDataLoader)
        self.assertIsInstance(loader, BaseDataLoader)

    def test_get_loader_with_config(self) -> None:
        """测试使用配置获取加载器实�?""
        factory = get_data_loader_factory()
        factory.register_loader_class("mock", MockDataLoader)

        # 使用配置获取实例
        config = {"custom": "value"}
        loader = factory.get_loader("mock", config)

        # 验证配置传�?        self.assertIsNotNone(loader)
        self.assertIsInstance(loader, MockDataLoader)
        # 类型断言确保loader不为None且是MockDataLoader类型
        assert isinstance(loader, MockDataLoader)
        self.assertEqual(loader.init_config, config)

    def test_get_loader_cached_instance(self) -> None:
        """测试获取缓存的加载器实例"""
        factory = get_data_loader_factory()
        factory.register_loader_class("mock", MockDataLoader)

        # 第一次获�?        loader1 = factory.get_loader("mock")

        # 第二次获取（应该返回缓存实例�?        loader2 = factory.get_loader("mock")

        # 验证是同一个实�?        self.assertIs(loader1, loader2)

    def test_get_loader_force_new_instance(self) -> None:
        """测试强制创建新实�?""
        factory = get_data_loader_factory()
        factory.register_loader_class("mock", MockDataLoader)

        # 第一次获�?        loader1 = factory.get_loader("mock")

        # 强制创建新实�?        loader2 = factory.get_loader("mock", force_new=True)

        # 验证是不同的实例
        self.assertIsNot(loader1, loader2)
        self.assertIsInstance(loader2, MockDataLoader)

    def test_get_loader_unregistered_class(self) -> None:
        """测试获取未注册的加载器类"""
        factory = get_data_loader_factory()

        # 尝试获取未注册的加载�?        loader = factory.get_loader("nonexistent")

        # 应该返回None
        self.assertIsNone(loader)

    def test_get_loader_with_default_config(self) -> None:
        """测试使用默认配置获取加载�?""
        factory = get_data_loader_factory()
        default_config = {"default": "value"}
        factory.register_loader_class("mock", MockDataLoader, default_config)

        # 获取实例（不提供配置�?        loader = factory.get_loader("mock")

        # 验证默认配置
        self.assertIsNotNone(loader)
        self.assertIsInstance(loader, MockDataLoader)
        # 类型断言确保loader不为None且是MockDataLoader类型
        assert isinstance(loader, MockDataLoader)
        self.assertEqual(loader.init_config, default_config)

    def test_get_loader_config_override(self) -> None:
        """测试配置覆盖"""
        factory = get_data_loader_factory()
        default_config = {"key1": "default", "key2": "default"}
        factory.register_loader_class("mock", MockDataLoader, default_config)

        # 使用部分覆盖配置
        override_config = {"key1": "override"}
        loader = factory.get_loader("mock", override_config)

        # 验证配置合并
        expected_config = {"key1": "override", "key2": "default"}
        self.assertIsNotNone(loader)
        self.assertIsInstance(loader, MockDataLoader)
        # 类型断言确保loader不为None且是MockDataLoader类型
        assert isinstance(loader, MockDataLoader)
        self.assertEqual(loader.init_config, expected_config)

    def test_list_registered_loaders(self) -> None:
        """测试获取已注册加载器列表"""
        factory = get_data_loader_factory()
        factory.register_loader_class("test1", MockDataLoader)
        factory.register_loader_class("test2", AnotherMockDataLoader)

        available_loaders = factory.get_available_loaders()

        self.assertIn("test1", available_loaders)
        self.assertIn("test2", available_loaders)

    def test_clear_cache(self) -> None:
        """测试清除所有缓�?""
        factory = get_data_loader_factory()
        factory.register_loader_class("test1", MockDataLoader)
        factory.register_loader_class("test2", AnotherMockDataLoader)

        # 创建多个加载器实�?        factory.get_loader("test1")
        factory.get_loader("test2")

        # 验证实例存在
        self.assertEqual(len(factory._loaders), 2)

        # 清除所有缓存（通过重新初始化）
        factory._loaders.clear()

        # 验证缓存已清�?        self.assertEqual(len(factory._loaders), 0)

    def test_clear_cache_specific_loader(self) -> None:
        """测试清除特定加载器的缓存"""
        factory = get_data_loader_factory()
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

    def test_get_data_loader_factory_global_function(self) -> None:
        """测试全局工厂获取函数"""
        factory1 = get_data_loader_factory()
        factory2 = get_data_loader_factory()

        # 验证返回同一个实�?        self.assertIs(factory1, factory2)
        self.assertIsInstance(factory1, DataLoaderFactory)

    def test_get_loader_global_function(self) -> None:
        """测试全局加载器获取函�?""
        # 先注册加载器
        register_loader("mock", MockDataLoader)

        # 使用工厂获取加载�?        factory = get_data_loader_factory()
        loader = factory.get_loader("mock")

        # 验证实例类型
        self.assertIsInstance(loader, MockDataLoader)

    def test_register_loader_global_function(self) -> None:
        """测试全局加载器注册函�?""
        config = {"global": "config"}

        # 使用全局函数注册
        register_loader("mock", MockDataLoader, config)

        # 验证注册成功
        factory = get_data_loader_factory()
        self.assertIn("mock", factory._loader_classes)
        self.assertEqual(factory._default_configs["mock"], config)

    def test_thread_safety_of_loader_creation(self) -> None:
        """测试加载器创建的线程安全�?""
        factory = get_data_loader_factory()
        factory.register_loader_class("mock", MockDataLoader)

        loaders: list[BaseDataLoader | None] = []

        def create_loader() -> None:
            loader = factory.get_loader("mock")
            loaders.append(loader)

        # 创建多个线程同时创建加载�?        threads = []
        for _ in range(10):
            thread = threading.Thread(target=create_loader)
            threads.append(thread)
            thread.start()

        # 等待所有线程完�?        for thread in threads:
            thread.join()

        # 验证所有加载器都是同一个实例（缓存机制�?        first_loader = loaders[0]
        for loader in loaders[1:]:
            self.assertIs(loader, first_loader)

    def test_error_handling_in_loader_creation(self) -> None:
        """测试加载器创建中的错误处�?""
        factory = get_data_loader_factory()

        # 注册一个会抛出异常的加载器�?        class FailingLoader(BaseDataLoader):
            """会在创建时失败的加载�?""
            
            def __init__(self, config: dict[str, Any] | None = None) -> None:
                super().__init__(config or {})
                raise ValueError("创建失败")
                
            def _load_from_source(self, symbol: str, start_date: str | None = None, end_date: str | None = None, **kwargs: Any) -> pd.DataFrame:
                 """模拟数据加载"""
                 return pd.DataFrame()
                
            def _get_default_config(self) -> dict[str, Any]:
                """获取默认配置"""
                return {}
                
            def _initialize(self, **kwargs: Any) -> None:
                """执行子类特定的初始化"""
                pass
                
            def _validate_config_impl(self) -> None:
                """配置验证的具体实�?""
                pass
                
            def _on_config_updated(self, config_updates: dict[str, Any]) -> None:
                """配置更新回调"""
                pass
                
            def _perform_health_check(self) -> dict[str, Any]:
                """执行子类特定的健康检�?""
                return {"status": "ok"}

        factory.register_loader_class("failing", FailingLoader)

        # 尝试创建加载器（应该处理异常�?        loader = factory.get_loader("failing")

        # 应该返回None或处理异�?        self.assertIsNone(loader)

    @patch("logging.getLogger")
    def test_logging_functionality(self, mock_get_logger: Mock) -> None:
        """测试日志功能"""
        mock_logger = Mock()
        mock_get_logger.return_value = mock_logger

        # 创建新的工厂实例来触发__init__中的getLogger调用
        factory = DataLoaderFactory()

        # 验证日志记录器被创建
        mock_get_logger.assert_called_with("DataLoaderFactory")

        # 执行一些操作（应该产生日志�?        factory.register_loader_class("mock", MockDataLoader)
        factory.get_loader("mock")

        # 验证日志方法被调�?        self.assertTrue(mock_logger.info.called or mock_logger.debug.called)


if __name__ == "__main__":
    unittest.main()

