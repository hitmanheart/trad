"""依赖注入集成测试

测试完整的依赖注入流程：
- 服务注册与解析集成
- Bootstrap初始化流程
- 服务间依赖关系
- 实际服务创建验证
- 配置驱动的服务管理
"""

import os
import sys
import unittest
from typing import Protocol
from unittest.mock import patch

# 添加项目根目录到路径
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../")))

from core.di.bootstrap import get_initialized_container, initialize_services
from core.di.service_container import ServiceContainer, get_container


class ITestDataService(Protocol):
    """测试数据服务接口"""

    def get_data(self) -> dict: ...


class ITestAnalysisService(Protocol):
    """测试分析服务接口"""

    def analyze(self, data: dict) -> str: ...


class MockDataService:
    """模拟数据服务"""

    def __init__(self, config: dict = None):
        self.config = config or {}

    def get_data(self) -> dict:
        return {"test_data": "mock_value", "config": self.config}


class MockAnalysisService:
    """模拟分析服务"""

    def __init__(self, data_service: ITestDataService):
        self.data_service = data_service

    def analyze(self, data: dict = None) -> str:
        if data is None:
            data = self.data_service.get_data()
        return f"analysis_result_{data.get('test_data', 'unknown')}"


class StringService:
    """字符串服务包装类，用于测试"""

    def __init__(self, name: str):
        self.__name__ = name

    def __str__(self):
        return self.__name__


class TestDIIntegration(unittest.TestCase):
    """依赖注入集成测试类"""

    def setUp(self):
        """测试前准备"""
        # 清理全局状态
        get_container().clear()

    def tearDown(self):
        """测试后清理"""
        get_container().clear()

    def test_basic_service_registration_and_resolution(self):
        """测试基本服务注册与解析"""
        container = get_container()

        # 注册服务
        container.register_singleton(ITestDataService, MockDataService)
        container.register_transient(
            ITestAnalysisService, lambda: MockAnalysisService(container.get(ITestDataService))
        )

        # 解析服务
        data_service = container.get(ITestDataService)
        analysis_service = container.get(ITestAnalysisService)

        # 验证服务功能
        self.assertIsInstance(data_service, MockDataService)
        self.assertIsInstance(analysis_service, MockAnalysisService)

        # 验证依赖注入
        result = analysis_service.analyze()
        self.assertEqual(result, "analysis_result_mock_value")

    def test_service_factory_integration(self):
        """测试服务工厂集成"""
        container = get_container()
        # factory变量未使用，直接移除

        # 注册数据服务
        container.register_singleton(ITestDataService, MockDataService)

        # 通过工厂创建分析服务（模拟实际场景）
        def create_analysis_service():
            data_service = container.get(ITestDataService)
            return MockAnalysisService(data_service)

        # 验证工厂模式
        analysis_service = create_analysis_service()
        result = analysis_service.analyze()

        self.assertEqual(result, "analysis_result_mock_value")

    @patch("core.di.bootstrap.register_data_catalog_services")
    def test_bootstrap_initialization(self, mock_register_services):
        """测试Bootstrap初始化流程"""

        # 模拟服务注册
        def mock_register():
            container = get_container()
            container.register_singleton(ITestDataService, MockDataService)

        mock_register_services.side_effect = mock_register

        # 执行初始化
        initialize_services()
        container = get_container()

        # 验证初始化结果
        self.assertIsNotNone(container)
        self.assertTrue(container.has(ITestDataService))
        mock_register_services.assert_called_once()

    def test_singleton_vs_transient_behavior(self):
        """测试单例与瞬态服务行为差异"""
        container = get_container()

        # 注册单例和瞬态服务
        container.register_singleton(MockDataService, MockDataService)
        transient_service = StringService("transient_service")
        container.register_transient(transient_service, MockDataService)

        # 获取单例服务
        singleton1 = container.get(MockDataService)
        singleton2 = container.get(MockDataService)

        # 获取瞬态服务
        transient1 = container.get(transient_service)
        transient2 = container.get(transient_service)

        # 验证行为差异
        self.assertIs(singleton1, singleton2)  # 单例：同一实例
        self.assertIsNot(transient1, transient2)  # 瞬态：不同实例

    def test_service_configuration_injection(self):
        """测试服务配置注入"""
        container = get_container()

        # 注册配置
        test_config = {"database_url": "test://localhost", "timeout": 30}
        config_service = StringService("config")
        container.register_instance(config_service, test_config)

        # 注册带配置的服务
        container.register_singleton(
            ITestDataService, lambda: MockDataService(container.get(config_service))
        )

        # 解析服务
        data_service = container.get(ITestDataService)
        data = data_service.get_data()

        # 验证配置注入
        self.assertEqual(data["config"], test_config)

    def test_service_dependency_chain(self):
        """测试服务依赖链"""
        container = get_container()

        # 构建依赖链：Config -> DataService -> AnalysisService
        config = {"source": "test_db"}
        config_service = StringService("config")
        container.register_instance(config_service, config)

        container.register_singleton(
            ITestDataService, lambda: MockDataService(container.get(config_service))
        )

        container.register_singleton(
            ITestAnalysisService, lambda: MockAnalysisService(container.get(ITestDataService))
        )

        # 解析最终服务
        analysis_service = container.get(ITestAnalysisService)
        result = analysis_service.analyze()

        # 验证整个依赖链
        self.assertEqual(result, "analysis_result_mock_value")

        # 验证配置传递
        data = analysis_service.data_service.get_data()
        self.assertEqual(data["config"]["source"], "test_db")

    def test_service_override_and_replacement(self):
        """测试服务覆盖与替换"""
        container = get_container()

        # 初始注册
        container.register_singleton(ITestDataService, MockDataService)
        original_service = container.get(ITestDataService)

        # 覆盖注册（需要清理缓存才能生效）
        class EnhancedDataService(MockDataService):
            def get_data(self) -> dict:
                data = super().get_data()
                data["enhanced"] = True
                return data

        # 清理单例缓存以允许覆盖
        service_name = ITestDataService.__name__
        if service_name in container._singletons:
            del container._singletons[service_name]

        container.register_singleton(ITestDataService, EnhancedDataService)
        new_service = container.get(ITestDataService)

        # 验证服务替换
        self.assertIsNot(original_service, new_service)
        self.assertIsInstance(new_service, EnhancedDataService)

        data = new_service.get_data()
        self.assertTrue(data.get("enhanced", False))

    def test_error_handling_and_fallback(self):
        """测试错误处理与回退机制"""
        container = get_container()

        # 注册会抛出异常的服务
        def failing_factory():
            raise Exception("Service creation failed")

        failing_service = StringService("failing_service")
        container.register_singleton(failing_service, failing_factory)

        # 验证异常处理 - 使用具体的异常类型而不是通用的Exception
        with self.assertRaisesRegex(Exception, "Service creation failed"):
            container.get(failing_service)

        # 验证未注册服务抛出异常
        non_existent_service = StringService("non_existent_service")
        with self.assertRaises(ValueError):
            container.get(non_existent_service)

    def test_container_isolation(self):
        """测试容器隔离性"""
        # 创建独立容器
        container1 = ServiceContainer()
        container2 = ServiceContainer()

        # 在不同容器中注册不同服务
        service1 = StringService("service")
        service2 = StringService("service")
        container1.register_singleton(service1, lambda: MockDataService({"container": 1}))
        container2.register_singleton(service2, lambda: MockDataService({"container": 2}))

        # 验证隔离性
        service_instance1 = container1.get(service1)
        service_instance2 = container2.get(service2)

        data1 = service_instance1.get_data()
        data2 = service_instance2.get_data()

        self.assertEqual(data1["config"]["container"], 1)
        self.assertEqual(data2["config"]["container"], 2)

    @patch("core.di.bootstrap.register_data_catalog_services")
    def test_initialized_container_caching(self, mock_register_services):
        """测试初始化容器缓存"""
        # 清理容器状态
        container = get_container()
        container.clear()

        # 模拟服务注册
        mock_register_services.return_value = None

        # 多次获取初始化容器
        container1 = get_initialized_container()
        container2 = get_initialized_container()

        # 验证缓存行为
        self.assertIs(container1, container2)

        # 验证初始化调用（可能因为其他测试已经调用过）
        self.assertGreaterEqual(mock_register_services.call_count, 1)

    def test_real_service_integration_simulation(self):
        """测试真实服务集成模拟"""
        container = get_container()

        # 模拟真实服务注册（类似实际的数据目录服务）
        class MockCatalogService:
            def __init__(self, config: dict):
                self.config = config

            def get_metadata(self, symbol: str) -> dict:
                return {
                    "symbol": symbol,
                    "source": self.config.get("source", "default"),
                    "last_updated": "2024-01-01",
                }

        class MockGapAnalysisService:
            def __init__(self, catalog_service):
                self.catalog_service = catalog_service

            def analyze_gaps(self, symbols: list) -> dict:
                results = {}
                for symbol in symbols:
                    metadata = self.catalog_service.get_metadata(symbol)
                    results[symbol] = {
                        "has_data": True,
                        "source": metadata["source"],
                        "quality": "high",
                    }
                return results

        # 注册服务链
        config = {"source": "bloomberg", "timeout": 30}
        catalog_config = StringService("catalog_config")
        catalog_service = StringService("catalog_service")
        gap_analysis_service = StringService("gap_analysis_service")

        container.register_instance(catalog_config, config)

        container.register_singleton(
            catalog_service, lambda: MockCatalogService(container.get(catalog_config))
        )

        container.register_singleton(
            gap_analysis_service, lambda: MockGapAnalysisService(container.get(catalog_service))
        )

        # 执行集成测试
        gap_service = container.get(gap_analysis_service)
        results = gap_service.analyze_gaps(["AAPL", "GOOGL"])

        # 验证集成结果
        self.assertEqual(len(results), 2)
        self.assertEqual(results["AAPL"]["source"], "bloomberg")
        self.assertEqual(results["GOOGL"]["source"], "bloomberg")
        self.assertTrue(results["AAPL"]["has_data"])
        self.assertTrue(results["GOOGL"]["has_data"])


if __name__ == "__main__":
    unittest.main()
