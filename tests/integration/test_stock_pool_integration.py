"""
股票池管理器集成测试
测试工厂类与实际组件的集成效果
"""

import threading
import unittest

from trad_data.loader.data_loader import DataLoader
from trad_data.stock_pool_factory import (
    StockPoolManagerFactory,
    get_configured_stock_pool_manager,
    get_stock_pool_manager_factory,
    reset_factory,
)
from trad_data.stock_pool_manager import StockPoolManager


class TestStockPoolIntegration(unittest.TestCase):
    """股票池管理器集成测试类"""

    def setUp(self):
        """测试前准备"""
        # 重置工厂状态
        reset_factory()

    def tearDown(self):
        """测试后清理"""
        # 重置工厂状态
        reset_factory()

    def test_factory_singleton_integration(self):
        """测试工厂单例模式集成"""
        factory1 = get_stock_pool_manager_factory()
        factory2 = get_stock_pool_manager_factory()

        # 验证单例
        self.assertIs(factory1, factory2)

        # 验证工厂类型
        self.assertIsInstance(factory1, StockPoolManagerFactory)

    def test_stock_pool_manager_creation_integration(self):
        """测试股票池管理器创建集成"""
        factory = get_stock_pool_manager_factory()

        # 创建股票池管理器
        spm = factory.get_stock_pool_manager()

        # 验证创建成功
        self.assertIsInstance(spm, StockPoolManager)
        self.assertIsNotNone(spm.data_loader)

        # 验证同一工厂返回相同实例
        spm2 = factory.get_stock_pool_manager()
        self.assertIs(spm, spm2)

    def test_data_loader_creation_integration(self):
        """测试数据加载器创建集成"""
        factory = get_stock_pool_manager_factory()

        # 获取数据加载器
        data_loader = factory.get_data_loader()

        # 验证创建成功
        self.assertIsInstance(data_loader, DataLoader)

        # 获取股票池管理器
        spm = factory.get_stock_pool_manager()

        # 验证数据加载器已注入
        self.assertIsNotNone(spm.data_loader)

    def test_configured_stock_pool_manager_integration(self):
        """测试配置化股票池管理器集成"""
        config = {"lightweight_mode": True, "cache_enabled": True}

        # 获取配置化管理器
        spm = get_configured_stock_pool_manager(config)

        # 验证创建成功
        self.assertIsInstance(spm, StockPoolManager)
        self.assertIsNotNone(spm.data_loader)

    def test_factory_reset_integration(self):
        """测试工厂重置集成"""
        factory = get_stock_pool_manager_factory()

        # 创建股票池管理器
        spm1 = factory.get_stock_pool_manager()

        # 重置工厂状态
        factory.reset()

        # 获取新管理器
        spm2 = factory.get_stock_pool_manager()

        # 验证重置效果（工厂是单例，但管理器实例应该不同）
        self.assertIsNot(spm1, spm2)

    def test_thread_safety_integration(self):
        """测试线程安全集成"""
        results = []

        def create_manager():
            factory = get_stock_pool_manager_factory()
            spm = factory.get_stock_pool_manager()
            results.append(spm)

        # 创建多个线程
        threads = []
        for _ in range(5):
            thread = threading.Thread(target=create_manager)
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证所有线程获得相同实例
        self.assertEqual(len(results), 5)
        for spm in results[1:]:
            self.assertIs(spm, results[0])

    def test_factory_status_integration(self):
        """测试工厂状态集成"""
        factory = get_stock_pool_manager_factory()

        # 检查初始状态
        status = factory.get_status()
        self.assertIn("factory_initialized", status)
        self.assertIn("stock_pool_manager_created", status)
        self.assertIn("data_loader_created", status)

        # 创建管理器后检查状态
        factory.get_stock_pool_manager()
        status = factory.get_status()
        self.assertTrue(status["stock_pool_manager_created"])


if __name__ == "__main__":
    unittest.main()
