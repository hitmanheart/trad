"""
股票池管理器端到端测试

在Docker环境中测试完整的股票池管理流程，包括：
1. 工厂类创建和配置
2. 数据加载器注入
3. 轻量级模式股票池获取
4. 各组件间的实际交互
"""

import os
import sys
import threading
import time
import unittest

# 添加项目根目录到路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from config.unified_config import UnifiedConfigManager
from trad_data.loader.data_loader import DataLoader
from trad_data.stock_pool_factory import (
    StockPoolManagerFactory,
    get_configured_stock_pool_manager,
    get_stock_pool_manager_factory,
    reset_factory,
)
from trad_data.stock_pool_manager import StockPoolManager


class TestStockPoolE2E(unittest.TestCase):
    """股票池管理器端到端测试类"""

    def setUp(self):
        """测试前准备"""
        # 重置工厂状态
        reset_factory()

    def tearDown(self):
        """测试后清理"""
        # 重置工厂状态
        reset_factory()

    def test_factory_creation_and_configuration(self):
        """测试工厂创建和配置"""
        # 获取工厂实例
        factory = get_stock_pool_manager_factory()

        # 验证工厂实例创建成功
        self.assertIsInstance(factory, StockPoolManagerFactory)

        # 验证工厂状态
        status = factory.get_status()
        self.assertTrue(status["factory_initialized"])
        self.assertFalse(status["stock_pool_manager_created"])
        self.assertFalse(status["data_loader_created"])

    def test_stock_pool_manager_creation_e2e(self):
        """测试股票池管理器端到端创建"""
        # 获取工厂实例
        factory = get_stock_pool_manager_factory()

        # 创建股票池管理器
        spm = factory.get_stock_pool_manager()

        # 验证创建成功
        self.assertIsInstance(spm, StockPoolManager)
        self.assertIsNotNone(spm.data_loader)

        # 验证工厂状态更新
        status = factory.get_status()
        self.assertTrue(status["stock_pool_manager_created"])
        self.assertTrue(status["data_loader_created"])

    def test_data_loader_integration_e2e(self):
        """测试数据加载器集成端到端"""
        factory = get_stock_pool_manager_factory()

        # 获取数据加载器
        data_loader = factory.get_data_loader()
        self.assertIsInstance(data_loader, DataLoader)

        # 获取股票池管理器
        spm = factory.get_stock_pool_manager()

        # 验证数据加载器已正确注入
        self.assertIsNotNone(spm.data_loader)
        self.assertIsInstance(spm.data_loader, DataLoader)

    def test_configured_stock_pool_manager_e2e(self):
        """测试配置化股票池管理器端到端"""
        # 创建配置管理器
        config_manager = UnifiedConfigManager()

        # 获取配置化股票池管理器
        spm = get_configured_stock_pool_manager(config_manager)

        # 验证创建成功
        self.assertIsInstance(spm, StockPoolManager)
        self.assertIsNotNone(spm.data_loader)

    def test_multiple_component_usage_e2e(self):
        """测试多组件使用端到端"""
        # 模拟多个组件同时使用工厂
        factory1 = get_stock_pool_manager_factory()
        factory2 = get_stock_pool_manager_factory()

        # 验证是同一个工厂实例
        self.assertIs(factory1, factory2)

        # 从不同工厂获取管理器
        spm1 = factory1.get_stock_pool_manager()
        spm2 = factory2.get_stock_pool_manager()

        # 验证是同一个管理器实例
        self.assertIs(spm1, spm2)

        # 验证都有数据加载器
        self.assertIsNotNone(spm1.data_loader)
        self.assertIsNotNone(spm2.data_loader)

    def test_error_recovery_e2e(self):
        """测试错误恢复端到端"""
        factory = get_stock_pool_manager_factory()

        # 正常创建管理器
        spm1 = factory.get_stock_pool_manager()
        self.assertIsInstance(spm1, StockPoolManager)

        # 重置工厂
        factory.reset()

        # 重新创建管理器
        spm2 = factory.get_stock_pool_manager()
        self.assertIsInstance(spm2, StockPoolManager)

        # 验证是不同的实例
        self.assertIsNot(spm1, spm2)

    def test_performance_characteristics_e2e(self):
        """测试性能特征端到端"""
        # 测试多次获取的性能
        factory = get_stock_pool_manager_factory()

        start_time = time.time()

        # 多次获取应该很快（因为是单例）
        for _ in range(10):
            spm = factory.get_stock_pool_manager()
            self.assertIsInstance(spm, StockPoolManager)

        end_time = time.time()

        # 验证性能（10次获取应该在1秒内完成）
        self.assertLess(end_time - start_time, 1.0)

    def test_thread_safety_e2e(self):
        """测试线程安全端到端"""
        results = []

        def worker():
            factory = get_stock_pool_manager_factory()
            spm = factory.get_stock_pool_manager()
            results.append(spm)

        # 创建多个线程
        threads = []
        for _ in range(10):
            thread = threading.Thread(target=worker)
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证所有线程获得相同实例
        self.assertEqual(len(results), 10)
        for spm in results[1:]:
            self.assertIs(spm, results[0])

    def test_docker_environment_compatibility(self):
        """测试Docker环境兼容性"""
        # 检查是否在Docker环境中
        is_docker = os.path.exists("/.dockerenv") or os.environ.get("DOCKER_ENV") == "true"

        if is_docker:
            # 在Docker环境中测试基本功能
            factory = get_stock_pool_manager_factory()
            self.assertIsNotNone(factory)

            # 测试创建管理器
            spm = factory.get_stock_pool_manager()
            self.assertIsInstance(spm, StockPoolManager)

            # 测试数据加载器
            data_loader = factory.get_data_loader()
            self.assertIsInstance(data_loader, DataLoader)
        else:
            # 非Docker环境，跳过此测试
            self.skipTest("不在Docker环境中，跳过Docker兼容性测试")

    def test_full_workflow_e2e(self):
        """测试完整工作流程端到端"""
        # 1. 获取工厂
        factory = get_stock_pool_manager_factory()
        self.assertIsInstance(factory, StockPoolManagerFactory)

        # 2. 检查初始状态
        status = factory.get_status()
        self.assertTrue(status["factory_initialized"])

        # 3. 创建数据加载器
        data_loader = factory.get_data_loader()
        self.assertIsInstance(data_loader, DataLoader)

        # 4. 创建股票池管理器
        spm = factory.get_stock_pool_manager()
        self.assertIsInstance(spm, StockPoolManager)

        # 5. 验证数据加载器已注入
        self.assertIsNotNone(spm.data_loader)

        # 6. 检查最终状态
        final_status = factory.get_status()
        self.assertTrue(final_status["stock_pool_manager_created"])
        self.assertTrue(final_status["data_loader_created"])

        # 7. 测试重复获取（应该返回相同实例）
        spm2 = factory.get_stock_pool_manager()
        self.assertIs(spm, spm2)


if __name__ == "__main__":
    unittest.main()
