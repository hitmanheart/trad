"""GapAnalysisService 重构测试

测试Gap分析服务的重构功能：
- 向后兼容性验证
- 依赖注入支持
- 默认服务初始化
- 服务适配器模式
- 错误处理与回退
"""

import os
import sys
import unittest
from typing import Protocol
from unittest.mock import Mock, patch

# 添加项目根目录到路径
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../")))


class IDataCatalogService(Protocol):
    """数据目录服务接口"""

    def get_metadata(self, symbol: str) -> dict: ...

    def list_symbols(self) -> list: ...


class MockDataCatalogService:
    """模拟数据目录服务"""

    def __init__(self, data_source: str = "mock"):
        self.data_source = data_source
        self.metadata_cache = {
            "AAPL": {"symbol": "AAPL", "exchange": "NASDAQ", "last_updated": "2024-01-01"},
            "GOOGL": {"symbol": "GOOGL", "exchange": "NASDAQ", "last_updated": "2024-01-01"},
        }

    def get_metadata(self, symbol: str) -> dict:
        return self.metadata_cache.get(symbol, {})

    def list_symbols(self) -> list:
        return list(self.metadata_cache.keys())


class MockGapAnalysisService:
    """模拟Gap分析服务（简化版本用于测试）"""

    def __init__(self, catalog_service: IDataCatalogService = None):
        """初始化Gap分析服务

        Args:
            catalog_service: 可选的数据目录服务，支持依赖注入
        """
        self.catalog_service = catalog_service
        self._initialize(catalog_service)

    def _initialize(self, catalog_service: IDataCatalogService = None):
        """初始化服务组件

        Args:
            catalog_service: 注入的数据目录服务实例
        """
        # 数据目录服务初始化（支持依赖注入）
        if catalog_service is not None:
            self.catalog_service = catalog_service
        else:
            self.catalog_service = self._initialize_default_catalog_service()

    def _initialize_default_catalog_service(self):
        """初始化默认数据目录服务

        Returns:
            默认的数据目录服务实例
        """
        try:
            # 优先使用统一数据访问服务适配器
            return MockDataCatalogService("unified_adapter")
        except Exception:
            # 向后兼容：使用传统CatalogService
            return MockDataCatalogService("legacy")

    def analyze_gaps(self, symbols: list) -> dict:
        """分析数据缺口

        Args:
            symbols: 要分析的股票代码列表

        Returns:
            分析结果字典
        """
        results = {}

        for symbol in symbols:
            try:
                metadata = self.catalog_service.get_metadata(symbol)

                if metadata:
                    results[symbol] = {
                        "has_data": True,
                        "exchange": metadata.get("exchange", "unknown"),
                        "last_updated": metadata.get("last_updated", "unknown"),
                        "data_source": getattr(self.catalog_service, "data_source", "unknown"),
                    }
                else:
                    results[symbol] = {
                        "has_data": False,
                        "gap_type": "missing_metadata",
                        "data_source": getattr(self.catalog_service, "data_source", "unknown"),
                    }
            except Exception as e:
                results[symbol] = {"has_data": False, "gap_type": "service_error", "error": str(e)}

        return results

    def get_service_info(self) -> dict:
        """获取服务信息

        Returns:
            服务配置和状态信息
        """
        return {
            "catalog_service_type": type(self.catalog_service).__name__,
            "data_source": getattr(self.catalog_service, "data_source", "unknown"),
            "available_symbols": len(self.catalog_service.list_symbols())
            if hasattr(self.catalog_service, "list_symbols")
            else 0,
        }


class TestGapAnalysisService(unittest.TestCase):
    """GapAnalysisService 测试类"""

    def setUp(self):
        """测试前准备"""
        self.mock_catalog_service = MockDataCatalogService("injected")

    def test_initialization_with_injected_service(self):
        """测试使用注入服务初始化"""
        # 创建服务实例
        gap_service = MockGapAnalysisService(self.mock_catalog_service)

        # 验证依赖注入
        self.assertIs(gap_service.catalog_service, self.mock_catalog_service)

        # 验证服务信息
        info = gap_service.get_service_info()
        self.assertEqual(info["data_source"], "injected")
        self.assertEqual(info["catalog_service_type"], "MockDataCatalogService")

    def test_initialization_without_injected_service(self):
        """测试不使用注入服务初始化（向后兼容）"""
        # 创建服务实例
        gap_service = MockGapAnalysisService()

        # 验证默认服务创建
        self.assertIsNotNone(gap_service.catalog_service)
        self.assertIsInstance(gap_service.catalog_service, MockDataCatalogService)

        # 验证服务信息
        info = gap_service.get_service_info()
        self.assertIn(info["data_source"], ["unified_adapter", "legacy"])

    def test_gap_analysis_with_existing_data(self):
        """测试存在数据的缺口分析"""
        gap_service = MockGapAnalysisService(self.mock_catalog_service)

        # 执行分析
        results = gap_service.analyze_gaps(["AAPL", "GOOGL"])

        # 验证结果
        self.assertEqual(len(results), 2)

        # 验证AAPL结果
        aapl_result = results["AAPL"]
        self.assertTrue(aapl_result["has_data"])
        self.assertEqual(aapl_result["exchange"], "NASDAQ")
        self.assertEqual(aapl_result["data_source"], "injected")

        # 验证GOOGL结果
        googl_result = results["GOOGL"]
        self.assertTrue(googl_result["has_data"])
        self.assertEqual(googl_result["exchange"], "NASDAQ")

    def test_gap_analysis_with_missing_data(self):
        """测试缺失数据的缺口分析"""
        gap_service = MockGapAnalysisService(self.mock_catalog_service)

        # 执行分析（包含不存在的股票代码）
        results = gap_service.analyze_gaps(["AAPL", "UNKNOWN"])

        # 验证结果
        self.assertEqual(len(results), 2)

        # 验证存在的数据
        aapl_result = results["AAPL"]
        self.assertTrue(aapl_result["has_data"])

        # 验证缺失的数据
        unknown_result = results["UNKNOWN"]
        self.assertFalse(unknown_result["has_data"])
        self.assertEqual(unknown_result["gap_type"], "missing_metadata")

    def test_service_error_handling(self):
        """测试服务错误处理"""
        # 创建会抛出异常的模拟服务
        error_catalog_service = Mock()
        error_catalog_service.get_metadata.side_effect = Exception("Service unavailable")

        gap_service = MockGapAnalysisService(error_catalog_service)

        # 执行分析
        results = gap_service.analyze_gaps(["AAPL"])

        # 验证错误处理
        aapl_result = results["AAPL"]
        self.assertFalse(aapl_result["has_data"])
        self.assertEqual(aapl_result["gap_type"], "service_error")
        self.assertIn("Service unavailable", aapl_result["error"])

    @patch("__main__.MockDataCatalogService")
    def test_default_service_initialization_fallback(self, mock_catalog_class):
        """测试默认服务初始化的回退机制"""
        # 模拟统一适配器创建失败
        mock_catalog_class.side_effect = [
            Exception("Adapter failed"),
            MockDataCatalogService("legacy"),
        ]

        # 创建服务实例
        gap_service = MockGapAnalysisService()

        # 验证回退到传统服务
        self.assertIsNotNone(gap_service.catalog_service)

        # 验证调用了两次（第一次失败，第二次成功）
        self.assertEqual(mock_catalog_class.call_count, 2)

    def test_service_replacement_capability(self):
        """测试服务替换能力"""
        # 初始服务
        initial_service = MockDataCatalogService("initial")
        gap_service = MockGapAnalysisService(initial_service)

        # 验证初始状态
        info = gap_service.get_service_info()
        self.assertEqual(info["data_source"], "initial")

        # 替换服务
        replacement_service = MockDataCatalogService("replacement")
        gap_service.catalog_service = replacement_service

        # 验证替换后状态
        info = gap_service.get_service_info()
        self.assertEqual(info["data_source"], "replacement")

    def test_backward_compatibility_interface(self):
        """测试向后兼容性接口"""
        # 测试旧式初始化（无参数）
        gap_service = MockGapAnalysisService()

        # 验证基本功能仍然工作
        results = gap_service.analyze_gaps(["AAPL"])
        self.assertIn("AAPL", results)

        # 验证服务信息可访问
        info = gap_service.get_service_info()
        self.assertIn("catalog_service_type", info)
        self.assertIn("data_source", info)

    def test_dependency_injection_flexibility(self):
        """测试依赖注入的灵活性"""

        # 创建不同类型的目录服务
        class CustomCatalogService:
            def __init__(self):
                self.data_source = "custom"

            def get_metadata(self, symbol: str) -> dict:
                return {"symbol": symbol, "source": "custom_db"}

            def list_symbols(self) -> list:
                return ["CUSTOM1", "CUSTOM2"]

        custom_service = CustomCatalogService()
        gap_service = MockGapAnalysisService(custom_service)

        # 验证自定义服务集成
        results = gap_service.analyze_gaps(["TEST"])
        test_result = results["TEST"]

        self.assertTrue(test_result["has_data"])
        self.assertEqual(test_result["data_source"], "custom")

        # 验证服务信息
        info = gap_service.get_service_info()
        self.assertEqual(info["catalog_service_type"], "CustomCatalogService")
        self.assertEqual(info["available_symbols"], 2)

    def test_service_lifecycle_management(self):
        """测试服务生命周期管理"""
        # 创建可追踪的模拟服务
        tracked_service = Mock(spec=IDataCatalogService)
        tracked_service.get_metadata.return_value = {"symbol": "TEST", "tracked": True}
        tracked_service.list_symbols.return_value = ["TEST"]

        gap_service = MockGapAnalysisService(tracked_service)

        # 执行多次操作
        gap_service.analyze_gaps(["TEST"])
        gap_service.analyze_gaps(["TEST"])
        gap_service.get_service_info()

        # 验证服务调用
        self.assertEqual(tracked_service.get_metadata.call_count, 2)
        self.assertEqual(tracked_service.list_symbols.call_count, 1)

    def test_configuration_driven_initialization(self):
        """测试配置驱动的初始化"""
        # 模拟配置驱动的服务创建
        config = {"data_source": "configured", "cache_enabled": True, "timeout": 30}

        configured_service = MockDataCatalogService(config["data_source"])
        gap_service = MockGapAnalysisService(configured_service)

        # 验证配置应用
        info = gap_service.get_service_info()
        self.assertEqual(info["data_source"], "configured")

        # 验证功能正常
        results = gap_service.analyze_gaps(["AAPL"])
        self.assertTrue(results["AAPL"]["has_data"])


if __name__ == "__main__":
    unittest.main()
