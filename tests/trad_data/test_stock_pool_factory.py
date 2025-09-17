"""股票池管理器工厂类测试

测试StockPoolManagerFactory的功能，包括：
1. 单例模式正确性
2. StockPoolManager实例创建和配置
3. DataLoader注入机制
4. 多线程安全性
"""

import threading
import unittest
from unittest.mock import Mock, patch

from trad_data.loader.data_loader import DataLoader
from trad_data.stock_pool_factory import (
    StockPoolManagerFactory,
    get_configured_stock_pool_manager,
    get_stock_pool_manager_factory,
    reset_factory,
)
from trad_data.stock_pool_manager import StockPoolManager


class TestStockPoolManagerFactory(unittest.TestCase):
    """股票池管理器工厂类测试"""

    def setUp(self):
        """测试前准备"""
        # 重置工厂单例状态
        StockPoolManagerFactory._instance = None
        StockPoolManagerFactory._stock_pool_manager = None
        StockPoolManagerFactory._data_loader = None
        reset_factory()

    def tearDown(self):
        """测试后清理"""
        # 重置工厂单例状态
        StockPoolManagerFactory._instance = None
        StockPoolManagerFactory._stock_pool_manager = None
        StockPoolManagerFactory._data_loader = None
        reset_factory()

    def test_singleton_pattern(self):
        """测试单例模式"""
        factory1 = StockPoolManagerFactory()
        factory2 = StockPoolManagerFactory()

        # 验证是同一个实例
        self.assertIs(factory1, factory2)
        self.assertIsInstance(factory1, StockPoolManagerFactory)

    def test_thread_safety(self):
        """测试多线程安全性"""
        instances = []

        def create_instance():
            factory = StockPoolManagerFactory()
            instances.append(factory)

        # 创建多个线程同时获取实例
        threads = []
        for _ in range(10):
            thread = threading.Thread(target=create_instance)
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证所有实例都是同一个
        self.assertEqual(len(instances), 10)
        for instance in instances:
            self.assertIs(instance, instances[0])

    def test_get_stock_pool_manager_basic(self):
        """测试基本的StockPoolManager获取"""
        factory = StockPoolManagerFactory()
        spm = factory.get_stock_pool_manager()

        # 验证返回StockPoolManager实例
        self.assertIsInstance(spm, StockPoolManager)

        # 验证DataLoader已注入
        self.assertIsNotNone(spm.data_loader)

    def test_instance_reuse(self):
        """测试实例复用"""
        with patch("core.data_manager_factory.get_loader") as mock_get_loader:
            mock_get_loader.return_value = Mock(spec=DataLoader)

            factory = StockPoolManagerFactory()

            # 第一次获取实例
            manager1 = factory.get_stock_pool_manager()
            self.assertIsInstance(manager1, StockPoolManager)

            # 第二次获取应该是同一个实例
            manager2 = factory.get_stock_pool_manager()
            self.assertIs(manager1, manager2)

    def test_force_recreate(self):
        """测试强制重新创建"""
        with patch("core.data_manager_factory.get_loader") as mock_get_loader:
            mock_get_loader.return_value = Mock(spec=DataLoader)

            factory = StockPoolManagerFactory()

            # 获取初始实例
            manager1 = factory.get_stock_pool_manager()

            # 强制重新创建
            manager2 = factory.get_stock_pool_manager(force_recreate=True)
            self.assertIsNot(manager1, manager2)

            # 再次获取应该是新实例
            manager3 = factory.get_stock_pool_manager()
            self.assertIs(manager2, manager3)

    def test_reset(self):
        """测试重置功能"""
        with patch("core.data_manager_factory.get_loader") as mock_get_loader:
            mock_get_loader.return_value = Mock(spec=DataLoader)

            factory = StockPoolManagerFactory()

            # 创建实例
            manager1 = factory.get_stock_pool_manager()

            # 重置
            factory.reset()

            # 重新获取应该是新实例
            manager2 = factory.get_stock_pool_manager()
            self.assertIsNot(manager1, manager2)

    def test_get_status(self):
        """测试状态获取"""
        factory = StockPoolManagerFactory()

        # 初始状态
        status = factory.get_status()
        self.assertFalse(status["stock_pool_manager_created"])
        self.assertFalse(status["data_loader_created"])
        self.assertTrue(status["factory_initialized"])

        # 创建实例后的状态
        with patch("core.data_manager_factory.get_loader") as mock_get_loader:
            mock_get_loader.return_value = Mock(spec=DataLoader)
            factory.get_stock_pool_manager()

            status = factory.get_status()
            self.assertTrue(status["stock_pool_manager_created"])
            self.assertTrue(status["data_loader_created"])
            self.assertTrue(status["factory_initialized"])


class TestGlobalFunctions(unittest.TestCase):
    """测试全局函数"""

    def setUp(self):
        """测试前准备"""
        reset_factory()

    def tearDown(self):
        """测试后清理"""
        reset_factory()

    def test_get_stock_pool_manager_factory(self):
        """测试获取全局工厂实例"""
        factory1 = get_stock_pool_manager_factory()
        factory2 = get_stock_pool_manager_factory()

        # 验证是同一个实例
        self.assertIs(factory1, factory2)
        self.assertIsInstance(factory1, StockPoolManagerFactory)

    @patch("core.data_manager_factory.get_loader")
    def test_get_configured_stock_pool_manager(self, mock_get_loader):
        """测试便捷函数"""
        mock_get_loader.return_value = Mock(spec=DataLoader)

        # 不带配置管理器
        manager1 = get_configured_stock_pool_manager()
        self.assertIsInstance(manager1, StockPoolManager)

        # 带配置管理器
        mock_config = Mock()
        manager2 = get_configured_stock_pool_manager(mock_config)
        self.assertIsInstance(manager2, StockPoolManager)


if __name__ == "__main__":
    unittest.main()
